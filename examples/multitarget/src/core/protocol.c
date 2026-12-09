#include "protocol.h"

const char *protocol_greeting(void) { return "workspace protocol v1"; }

int protocol_add(int a, int b) { return a + b; }
