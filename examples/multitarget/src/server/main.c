#include <stdio.h>
#include "../core/protocol.h"

int main(void) {
    printf("server: %s\n", protocol_greeting());
    return 0;
}
