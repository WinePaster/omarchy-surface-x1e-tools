// Asks QTEE to load each program, says what it answered, and takes the program out again.
#include <unistd.h>
#include "tests_private.h"
static const char *why(int r)
{
	static const char *text[] = { "invalid buffer", "rollback", "ELF signature error", "metadata invalid", "too many apps",
		"no name in metadata", "already loaded", "embedded image not found", "TZ heap full", "TA region full",
		"client credentials", "untrusted client" };
	if (r == 0) return "LOADED";
	return r >= 10 && r <= 21 ? text[r - 10] : "generic or transport error";
}
int main(int argc, char **argv)
{
	setvbuf(stdout, NULL, _IONBF, 0);
	alarm(40);
	test_print_diagnostics_info();
	struct qcomtee_object *root = test_get_root(), *env, *loader;
	if (root == QCOMTEE_OBJECT_NULL) return 1;
	env = test_get_client_env_object(root);
	if (env == QCOMTEE_OBJECT_NULL) return 2;
	loader = test_get_service_object(env, 3);
	if (loader == QCOMTEE_OBJECT_NULL) return 3;
	for (int i = 1; i < argc; i++) {
		struct qcomtee_param p[2];
		qcomtee_result_t result = -999;
		char *data;
		size_t size = test_read_file(argv[i], &data, 0);
		if (!size) continue;
		p[0].attr = QCOMTEE_UBUF_INPUT;
		p[0].ubuf.addr = data;
		p[0].ubuf.size = size;
		p[1].attr = QCOMTEE_OBJREF_OUTPUT;
		int ret = qcomtee_object_invoke(loader, 0, p, 2, &result);
		free(data);
		printf("RESULT %s: transport %d, answer %d (%s)\n", strrchr(argv[i], '/') + 1, ret, result, ret ? "transport" : why(result));
		if (ret || result) continue;
		struct qcomtee_object *control = p[1].object;
		if (strstr(argv[i], "skeleton")) {
			struct qcomtee_param a[2];
			uint32_t num[2] = { 19, 23 }, sum = 0;
			a[0].attr = QCOMTEE_OBJREF_OUTPUT;
			if (!qcomtee_object_invoke(control, 2, a, 1, &result) && !result) {
				struct qcomtee_object *app = a[0].object;
				a[0].attr = QCOMTEE_UBUF_INPUT;
				a[0].ubuf.addr = num; a[0].ubuf.size = sizeof num;
				a[1].attr = QCOMTEE_UBUF_OUTPUT;
				a[1].ubuf.addr = &sum; a[1].ubuf.size = sizeof sum;
				ret = qcomtee_object_invoke(app, 0, a, 2, &result);
				printf("RESULT 19 + 23 in the secure world: transport %d, answer %d, sum %u\n", ret, result, sum);
				qcomtee_object_refs_dec(app);
			} else printf("RESULT no app object, answer %d\n", result);
		}
		qcomtee_object_refs_dec(control);
	}
	qcomtee_object_refs_dec(loader);
	qcomtee_object_refs_dec(env);
	qcomtee_object_refs_dec(root);
	sleep(1);
	return 0;
}
