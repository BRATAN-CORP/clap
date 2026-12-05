#include <stdio.h>
#include "argparse.h"
#include "jsontool.h"

int main(int argc, const char **argv) {
    const char *file = NULL;
    const char *key = NULL;
    struct argparse_option options[] = {
        OPT_STRING('f', "file", &file, "JSON file to read"),
        OPT_STRING('k', "key", &key, "object key to extract"),
        OPT_END(),
    };
    struct argparse ap;
    argparse_init(&ap, options, NULL, 0);
    argparse_describe(&ap, "jsontool — extract a value from a JSON file", NULL);
    argparse_parse(&ap, argc, argv);
    if (!file || !key) {
        argparse_usage(&ap);
        return 2;
    }
    static char text[65536];
    if (!jsontool_read_file(file, text, sizeof(text))) {
        fprintf(stderr, "jsontool: cannot read %s\n", file);
        return 1;
    }
    char out[4096];
    if (jsontool_get(text, key, out, sizeof(out)) != 0) {
        fprintf(stderr, "jsontool: key '%s' not found or document invalid\n", key);
        return 1;
    }
    printf("%s\n", out);
    return 0;
}
