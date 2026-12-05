#include <stdio.h>
#include <string.h>
#include "../jsontool.h"

int main(void) {
    char out[256];
    if (jsontool_get("{\"answer\":42}", "answer", out, sizeof(out)) != 0) return 1;
    if (strcmp(out, "42") != 0) return 2;
    if (jsontool_get("{\"name\":\"clap\"}", "name", out, sizeof(out)) != 0) return 3;
    if (strcmp(out, "clap") != 0) return 4;
    if (jsontool_get("{\"missing\":1}", "other", out, sizeof(out)) == 0) return 5;
    if (jsontool_get("not json", "x", out, sizeof(out)) == 0) return 6;
    printf("jsontool tests passed\n");
    return 0;
}
