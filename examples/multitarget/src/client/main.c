#include <stdio.h>
#include "../core/protocol.h"

int main(void) {
    printf("client: %s, 2 + 3 = %d\n", protocol_greeting(), protocol_add(2, 3));
    return 0;
}
