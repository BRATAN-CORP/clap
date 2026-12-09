#include "config.h"
#include <stdio.h>

int main(void) {
#ifdef HAVE_PTHREAD_H
    printf("threads: yes\n");
#else
    printf("threads: no\n");
#endif
#ifdef HAVE_STRLCPY
    printf("strlcpy: yes\n");
#else
    printf("strlcpy: no\n");
#endif
#if HAVE_EPOLL
    printf("epoll: yes\n");
#else
    printf("epoll: no\n");
#endif
    printf("version: %s\n", GREETING_VERSION);
    return 0;
}
