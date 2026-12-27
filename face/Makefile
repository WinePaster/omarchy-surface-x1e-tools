# make: the engine for this machine. make OUT=DIR test: one that plays pictures from a file.
OUT ?= build
CXXFLAGS ?= -O2 -g0 -Wall -Wextra
FLAGS = -std=c++20 -fopenmp -fstack-protector-strong -D_FORTIFY_SOURCE=3 -Wl,-z,relro,-z,now
PARTS = main.cpp recognise.cpp

$(OUT)/surface-tools-face: $(PARTS) camera_ir.cpp camera.h recognise.h
	mkdir -p $(OUT)
	$(CXX) $(CXXFLAGS) $(FLAGS) -o $@ $(PARTS) camera_ir.cpp -lncnn

test: $(PARTS) camera_file.cpp camera.h recognise.h
	mkdir -p $(OUT)
	$(CXX) $(CXXFLAGS) $(FLAGS) -DFACE_TEST -o $(OUT)/surface-tools-face-test $(PARTS) camera_file.cpp -lncnn

.PHONY: test
