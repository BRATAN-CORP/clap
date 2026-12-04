/* zcat — decompress a .gz file to stdout, nothing but the zlib pin */
#include <stdio.h>
#include "zlib.h"

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: zcat <file.gz>\n");
        return 2;
    }
    gzFile f = gzopen(argv[1], "rb");
    if (!f) {
        fprintf(stderr, "cannot open %s\n", argv[1]);
        return 1;
    }
    unsigned char buf[16384];
    int n;
    while ((n = gzread(f, buf, sizeof(buf))) > 0) {
        fwrite(buf, 1, n, stdout);
    }
    gzclose(f);
    return 0;
}
