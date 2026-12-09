#include <greet.h>
#include <stdio.h>

int main(void) {
    char message[64];
    core_greet(message, sizeof message);
    printf("%s\n", message);
    return 0;
}
