#include "../include/greet.h"
#include <stdio.h>

int core_greet(char *out, int size) {
    return snprintf(out, (size_t)size, "hello from the core library");
}
