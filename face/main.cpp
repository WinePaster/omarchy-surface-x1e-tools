// surface-tools-face enroll|add|test|remove: runs as root, started by pkexec, for the user who asked.
// surface-tools-face verify: runs as root, started by systemd for each connection to SOCKET, and answers it
// with one word about the face of the user at the other end.
// surface-tools-face ask: runs as the user, started by PAM for the lock screen, and asks the one above.
// surface-tools-face check: runs as the user, for surface-tools doctor: do the models load and does the camera answer?
//
// The first alone reaches the saved faces, so the window only gets pictures and what to say about them: on
// stdout one line of JSON for each picture, followed by that many bytes of it. It ends when its
// stdin closes, and nothing is saved unless every step was done.
#include "recognise.h"

#include <algorithm>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <csignal>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <future>
#include <poll.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

namespace {
#ifdef FACE_TEST
const std::string MODELS = getenv("FACE_MODELS"), STORE = getenv("FACE_STORE");
const std::string SOCKET = getenv("FACE_SOCKET") ? getenv("FACE_SOCKET") : "";
constexpr double PAUSE = 0;
#else
const std::string MODELS = "/usr/local/lib/surface-tools/face", STORE = "/var/lib/surface-tools/face";
const std::string SOCKET = "/run/surface-tools-face.sock";
constexpr double PAUSE = 0.12;  // Seconds between two samples, so that they differ.
#endif
constexpr char MAGIC[8] = {'S', 'T', 'F', 'A', 'C', 'E', '1', '\n'};
constexpr size_t MOST = 60;  // Samples: three looks.
constexpr int SECONDS = 120;

// SFace's authors call two faces the same from 0.363. An unlock needs to be surer than that.
constexpr float SAME = 0.6f;
constexpr float SAME_FRONT = 0.5f, SAME_TURNED = 0.3f;  // Between the samples of one enrolment.
constexpr int IN_A_ROW = 3;

// For the lock screen: how long to look each time, how many comparisons make a stranger, and how many
// strangers there may be before only the password helps.
constexpr double LOOK = 5;
constexpr int COMPARED = 10, STRANGERS = 5;

struct Step { const char *hint; int samples; };
constexpr Step STEPS[] = {{"front", 6}, {"turn", 4}, {"turnBack", 4}, {"tilt", 3}, {"tiltBack", 3}};
constexpr int TOTAL = 20;

volatile sig_atomic_t stopped = 0;
void stop(int) { stopped = 1; }

double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }

bool closed() {
    pollfd input{STDIN_FILENO, POLLIN, 0};
    if (poll(&input, 1, 0) <= 0) return false;
    char ignored[64];
    return read(STDIN_FILENO, ignored, sizeof ignored) <= 0;
}

bool send(const void *data, size_t size) {
    auto *bytes = static_cast<const char *>(data);
    while (size) {
        ssize_t done = write(STDOUT_FILENO, bytes, size);
        if (done <= 0) return false;  // A signal ends us as well.
        bytes += done;
        size -= done;
    }
    return true;
}

__attribute__((format(printf, 1, 2))) bool say(const char *format, ...) {
    char line[512];
    va_list values;
    va_start(values, format);
    int length = vsnprintf(line, sizeof line, format, values);
    va_end(values);
    return send(line, std::min<size_t>(length, sizeof line - 1));
}

std::string owner() {
    for (const char *name : {"PKEXEC_UID", "SUDO_UID"}) {
        const char *value = getenv(name);
        if (value && *value && strlen(value) < 11 && strspn(value, "0123456789") == strlen(value)) return value;
    }
    throw Problem("user");
}

std::vector<Print> load(const std::string &path) {
    std::vector<Print> prints;
    FILE *file = fopen(path.c_str(), "rbe");
    if (!file) return prints;
    char magic[sizeof MAGIC];
    Print print;
    bool good = fread(magic, sizeof magic, 1, file) == 1 && !memcmp(magic, MAGIC, sizeof magic);
    while (good && prints.size() < MOST && fread(print.data(), sizeof print, 1, file) == 1) prints.push_back(print);
    fclose(file);
    return prints;
}

void save(const std::string &path, const std::vector<Print> &prints) {
    // The folder may be passed through, so that a user can see whether their own file is there; only root reads it.
    for (size_t slash = STORE.find('/', 1);; slash = STORE.find('/', slash + 1)) {
        mkdir(STORE.substr(0, slash).c_str(), slash == std::string::npos ? 0711 : 0755);
        if (slash == std::string::npos) break;
    }
    std::string fresh = path + ".new";
    unlink(fresh.c_str());
    int fd = open(fresh.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    bool good = fd >= 0 && write(fd, MAGIC, sizeof MAGIC) == sizeof MAGIC;
    ssize_t size = prints.size() * sizeof(Print);
    good = good && write(fd, prints.data(), size) == size && fsync(fd) == 0;
    if (fd >= 0) close(fd);
    if (!good || rename(fresh.c_str(), path.c_str())) {
        unlink(fresh.c_str());
        throw Problem("save");
    }
}

// The mean of the best three, so that one odd sample can't let anybody in.
float compare(const Print &print, const std::vector<Print> &known) {
    std::vector<float> scores;
    for (auto &one : known) scores.push_back(likeness(print, one));
    size_t best = std::min<size_t>(3, scores.size());
    if (!best) return 0;
    std::partial_sort(scores.begin(), scores.begin() + best, scores.end(), std::greater<>());
    float sum = 0;
    for (size_t i = 0; i < best; i++) sum += scores[i];
    return sum / best;
}

// The brightness of the middle of a face, without the background beside it.
float brightness(const uint8_t *picture, const Face &face) {
    int left = std::max(0, int(face.x + face.width / 6)), right = std::min(WIDTH, int(face.x + face.width * 5 / 6));
    int top = std::max(0, int(face.y)), bottom = std::min(HEIGHT, int(face.y + face.height));
    long sum = 0, count = 0;
    for (int y = top; y < bottom; y++)
        for (int x = left; x < right; x++) sum += picture[y * WIDTH + x], count++;
    return count ? float(sum) / count : 0;
}

// The sensor meters the whole picture, and a dark room behind it burns out the face. This holds the face instead.
class Exposure {
public:
    void follow(Camera &camera, float bright) {
        if (!set) camera.expose(target), set = true;
        if (++since < 8) return;  // The sensor needs some pictures to get there.
        int wanted = target;
        if (bright < 0) wanted = lost++ > 40 ? START : target;
        else {
            lost = 0;
            wanted = std::clamp(target - (bright > 160) + (bright < 80), -6, 2);
        }
        if (wanted == target) return;
        target = wanted;
        since = 0;
        camera.expose(target);
    }

private:
    static constexpr int START = -3;  // Half stops.
    int target = START, since = 0, lost = 0;
    bool set = false;
};

// Why this face can't be used yet, or null. Samples are taken near the middle; to be recognised, a face only has to be in the picture.
const char *placement(const std::vector<Face> &faces, float bright, bool testing) {
    if (faces.empty()) return "none";
    auto &face = faces[0];
    if (faces.size() > 1 && faces[1].width > face.width / 2) return "several";
    if (face.width < 110) return "closer";
    if (face.width > 340) return "back";
    float x = face.x + face.width / 2 - WIDTH / 2.f, y = face.y + face.height / 2 - HEIGHT / 2.f;
    bool cut = std::any_of(face.points.begin(), face.points.end(), [](auto &p) { return p[0] < 0 || p[1] < 0 || p[0] >= WIDTH || p[1] >= HEIGHT; });
    if (cut || (!testing && (std::abs(x) > WIDTH * 0.3f || std::abs(y) > HEIGHT * 0.3f))) return "middle";
    if (bright < 60 || bright > 190) return "light";
    return nullptr;
}

class Enrolment {
public:
    std::vector<Print> samples;
    int step = 0;

    const char *take(Recogniser &recogniser, const uint8_t *picture, const Face &face) {
        const char *hint = STEPS[step].hint;
        if (now() - last < PAUSE || !posed(face)) return hint;
        Print print = recogniser.print(picture, face);
        // Everything has to be the face of the first step.
        size_t front = std::min<size_t>(samples.size(), STEPS[0].samples);
        for (size_t i = 0; i < front; i++)
            if (likeness(print, samples[i]) < (step ? SAME_TURNED : SAME_FRONT)) {
                if (step == 0) *this = Enrolment();  // The first one may have been the odd one.
                return "same";
            }
        if (step == 0) turn += face.turn() / STEPS[0].samples, tilt += face.tilt() / STEPS[0].samples;
        samples.push_back(print);
        last = now();
        if (++taken == STEPS[step].samples) taken = 0, step++;
        return hint;
    }

private:
    int taken = 0;
    float turn = 0, tilt = 0, side = 0;  // The pose of the first step, and which way the first turn went.
    double last = 0;

    bool posed(const Face &face) {
        if (step == 0) return std::abs(face.turn()) < 0.15f;
        bool turning = step <= 2;
        float moved = turning ? face.turn() - turn : face.tilt() - tilt, least = turning ? 0.12f : 0.035f, most = turning ? 0.5f : 0.3f;
        if (std::abs(moved) < least || std::abs(moved) > most) return false;
        if (!turning && std::abs(face.turn() - turn) > 0.15f) return false;  // Up or down, not to a side.
        if (taken == 0 && step % 2 == 1) side = moved;
        return (moved > 0) == ((side > 0) == (step % 2 == 1));
    }
};

bool show(const uint8_t *picture, const char *hint, int done, int step, const Face *face, float bright, float score) {
    constexpr int W = WIDTH / 2, H = HEIGHT / 2;
    static uint8_t half[W * H];
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++) {
            const uint8_t *from = picture + y * 2 * WIDTH + x * 2;
            half[y * W + x] = (from[0] + from[1] + from[WIDTH] + from[WIDTH + 1]) / 4;
        }
    return say("{\"hint\":\"%s\",\"done\":%d,\"total\":%d,\"step\":%d,\"size\":%.0f,\"light\":%.0f,\"turn\":%.3f,\"tilt\":%.3f,\"score\":%.3f,"
               "\"width\":%d,\"height\":%d,\"bytes\":%d}\n",
               hint, done, TOTAL, step, face ? face->width : 0, bright, face ? face->turn() : 0, face ? face->tilt() : 0, score, W, H, W * H) &&
           send(half, sizeof half);
}

// Finds and compares faces, whichever way up the machine is held: a face that isn't there upright is
// looked for in the next picture turned by a quarter. The finder may take a face that lies on its side or its head
// for an upright one, so one that is not recognised is tried the other ways up as well.
class Watcher {
public:
    Watcher(Recogniser &recogniser, const std::vector<Print> &known) : recogniser(recogniser), known(known) {}
    Face face{};
    float bright = -1, score = 0;
    int compared = 0;

    const char *look(const uint8_t *picture) {
        const uint8_t *upright = quarter ? turned(picture) : picture;
        auto faces = recogniser.find(upright);
        score = 0;
        if (faces.empty() || !faces[0].upright()) {
            face = Face{};
            bright = -1;
            matches = 0;
            turn();
            return "none";
        }
        face = faces[0];
        bright = brightness(upright, face);
        if (const char *hint = placement(faces, bright, true)) {
            matches = 0;
            return hint;
        }
        score = compare(recogniser.print(upright, face), known);
        compared++;
        matches = score >= SAME ? matches + 1 : 0;
        if (matches) strange = 0;
        else if (++strange >= 6) turn();
        return matches >= IN_A_ROW ? "match" : matches ? "looking" : "stranger";
    }

private:
    Recogniser &recogniser;
    const std::vector<Print> &known;
    int matches = 0, strange = 0, quarter = 0;

    void turn() {
        quarter = (quarter + 1) % 4;
        strange = 0;
    }

    std::vector<uint8_t> other = std::vector<uint8_t>(WIDTH * HEIGHT);

    // The square in the middle, turned, with black beside it.
    const uint8_t *turned(const uint8_t *picture) {
        constexpr int N = HEIGHT, LEFT = (WIDTH - HEIGHT) / 2;
        for (int y = 0; y < N; y++)
            for (int x = 0; x < N; x++) {
                int from_x = quarter == 1 ? y : quarter == 2 ? N - 1 - x : N - 1 - y;
                int from_y = quarter == 1 ? N - 1 - x : quarter == 2 ? N - 1 - y : x;
                other[y * WIDTH + x + LEFT] = picture[from_y * WIDTH + from_x + LEFT];
            }
        return other.data();
    }
};

int work(const std::string &action) {
    std::string path = STORE + "/" + owner();
    if (action == "remove") {
        if (unlink(path.c_str()) && errno != ENOENT) throw Problem("save");
        say("{\"result\":\"removed\"}\n");
        return 0;
    }
    bool testing = action == "test";
    std::vector<Print> known;
    if (action != "enroll") known = load(path);
    if (testing && known.empty()) throw Problem("nobody");
    if (known.size() + TOTAL > MOST && !testing) throw Problem("full");

    Recogniser recogniser(MODELS);
    Enrolment enrolment;
    Exposure exposure;
    Camera camera;
    Watcher watcher(recogniser, known);
    int missed = 0, gone = 0;
    const char *shown = "none";
    for (double end = now() + SECONDS; now() < end;) {
        if (stopped || closed()) return 1;
        const uint8_t *picture = camera.next();
        if (!picture) {
            if (++missed > 3) throw Problem("camera.failed");
            continue;
        }
        missed = 0;
        if (testing) {
            const char *hint = watcher.look(picture);
            // While another way up is tried, a face that is there may be missed for some pictures.
            if (strcmp(hint, "none")) shown = hint, gone = 0;
            else if (++gone < 6) hint = shown;
            exposure.follow(camera, watcher.bright);
            if (!show(picture, hint, 0, 0, watcher.bright < 0 ? nullptr : &watcher.face, watcher.bright, watcher.score)) return 1;
            continue;
        }
        auto faces = recogniser.find(picture);
        const Face *face = faces.empty() ? nullptr : &faces[0];
        float bright = face ? brightness(picture, *face) : -1;
        exposure.follow(camera, bright);
        const char *hint = placement(faces, bright, false);
        if (!hint) hint = enrolment.take(recogniser, picture, *face);
        if (!show(picture, hint, enrolment.samples.size(), enrolment.step, face, bright, 0)) return 1;
        if (int(enrolment.samples.size()) == TOTAL) {
            known.insert(known.end(), enrolment.samples.begin(), enrolment.samples.end());
            save(path, known);
            say("{\"result\":\"saved\",\"room\":%s}\n", known.size() + TOTAL <= MOST ? "true" : "false");
            return 0;
        }
    }
    throw Problem("time");
}

// Answers with "yes", "no" after a stranger, or "none" when there was nobody to compare.
int verify() {
    ucred peer{};
    socklen_t size = sizeof peer;
    if (getsockopt(STDIN_FILENO, SOL_SOCKET, SO_PEERCRED, &peer, &size)) throw Problem("user");
    std::vector<Print> known = load(STORE + "/" + std::to_string(peer.uid));
    if (known.empty()) throw Problem("nobody");
    auto loading = std::async(std::launch::async, [] { return std::make_unique<Recogniser>(MODELS); });
    Camera camera;
    auto recogniser = loading.get();
    Watcher watcher(*recogniser, known);
    Exposure exposure;
    float best = 0;
    int missed = 0;
    for (double end = now() + LOOK; now() < end;) {
        if (stopped || closed()) return 1;
        const uint8_t *picture = camera.next();
        if (!picture) {
            if (++missed > 1) throw Problem("camera.failed");
            continue;
        }
        bool match = !strcmp(watcher.look(picture), "match");
        exposure.follow(camera, watcher.bright);
        best = std::max(best, watcher.score);
        if (match) {
            fprintf(stderr, "recognised user %u, likeness %.2f\n", peer.uid, watcher.score);
            say("yes\n");
            return 0;
        }
    }
    bool stranger = watcher.compared >= COMPARED;
    if (stranger) fprintf(stderr, "a face that is not user %u's, likeness %.2f at most\n", peer.uid, best);
    say(stranger ? "no\n" : "none\n");
    return 1;
}

// Without the light, which is root's.
int check() {
    Recogniser recogniser(MODELS);
    Camera camera(false);
    for (int tries = 0; tries < 3; tries++)
        if (camera.next()) {
            say("{\"result\":\"ready\"}\n");
            return 0;
        }
    throw Problem("camera.failed");
}

std::string line_of(const std::string &path) {
    char text[64] = "";
    if (FILE *file = fopen(path.c_str(), "re")) {
        if (!fgets(text, sizeof text, file)) text[0] = 0;
        fclose(file);
    }
    return text;
}

void put(const std::string &path, const std::string &text) {
    if (FILE *file = fopen((path + ".new").c_str(), "we")) {
        fputs(text.c_str(), file);
        fclose(file);
        rename((path + ".new").c_str(), path.c_str());
    }
}

// Exits with 0 only when the service said yes. The lock screen starts this again and again while its screen is on.
int ask() {
    prctl(PR_SET_PDEATHSIG, SIGTERM);
    // PAM passes this on. The lock screen takes a way in that says nothing for a broken one.
    say("looking\n");
#ifdef FACE_TEST
    std::string folder = getenv("FACE_RUNTIME");
#else
    std::string folder = "/run/user/" + std::to_string(getuid()) + "/surface-tools";
#endif
    // Whoever locks the screen still sits before it. The plugin writes from when on a face may open it again.
    int strangers = atoi(line_of(folder + "/face-strangers").c_str());
    auto counts = [&] {
        std::string from = line_of(folder + "/face-from");
        return !from.empty() && time(nullptr) >= atoll(from.c_str()) && strangers < STRANGERS;
    };
    if (!counts()) {
        put(folder + "/face-state", strangers >= STRANGERS ? "limit" : "wait");
        // Look at once when the touch comes.
        for (int i = 0; i < 30 && !counts(); i++) usleep(50000);
        if (!counts()) return 1;
    }
    put(folder + "/face-state", "looking");
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    sockaddr_un address{};
    address.sun_family = AF_UNIX;
    strncpy(address.sun_path, SOCKET.c_str(), sizeof address.sun_path - 1);
    std::string answer;
    if (fd >= 0 && connect(fd, reinterpret_cast<sockaddr *>(&address), sizeof address) == 0) {
        timeval limit{time_t(LOOK) + 5, 0};
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof limit);
        char part[128];
        for (ssize_t got; (got = read(fd, part, sizeof part)) > 0 && answer.size() < 256;) answer.append(part, got);
    }
    if (answer == "yes\n") {
        put(folder + "/face-state", "yes");
        return 0;
    }
    if (answer == "no\n") put(folder + "/face-strangers", std::to_string(++strangers));
    bool known = answer == "no\n" || answer == "none\n";
    put(folder + "/face-state", strangers >= STRANGERS ? "limit" : answer == "no\n" ? "stranger" : known ? "none" : "failed");
    if (!known) sleep(2);  // Something is wrong; no need to hurry.
    return 1;
}

int guarded(const std::string &action) {
    try {
        return action == "verify" ? verify() : action == "check" ? check() : work(action);
    } catch (const Problem &problem) {
        say("{\"error\":\"%s\"}\n", problem.what());
        fprintf(stderr, "problem: %s\n", problem.what());
    } catch (const std::exception &) {
        say("{\"error\":\"failed\"}\n");
    }
    return 1;
}
}  // namespace

int main(int count, char **values) {
    std::string action = count == 2 ? values[1] : "";
    signal(SIGPIPE, SIG_IGN);
    if (action == "ask") return ask();
    if (action != "verify" && action != "enroll" && action != "add" && action != "test" && action != "remove" && action != "check") {
        fprintf(stderr, "usage: surface-tools-face enroll|add|test|remove|verify|ask|check\n");
        return 2;
    }
    umask(0022);
    struct sigaction handler{};
    handler.sa_handler = stop;  // Without SA_RESTART, so that waiting ends too.
    for (int signal : {SIGTERM, SIGINT, SIGHUP, SIGALRM}) sigaction(signal, &handler, nullptr);

    // The parent only waits, to put the light out if the child crashes.
    pid_t parent = getpid(), child = fork();
    if (child < 0) return 1;
    if (child == 0) {
        prctl(PR_SET_PDEATHSIG, SIGTERM);
        if (getppid() != parent) return 1;
        alarm(SECONDS + 10);
        int code = guarded(action);
        fflush(nullptr);
        _exit(code);
    }
    int status = 0;
    while (waitpid(child, &status, 0) < 0 && errno == EINTR) kill(child, SIGTERM);
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    light_off();
    say("{\"error\":\"failed\"}\n");
    return 1;
}
