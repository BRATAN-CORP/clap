#include <stdio.h>
#include <string.h>
#include <zlib.h>

int main(void) {
    const unsigned char input[] = "clap dependency example";
    unsigned char compressed[128];
    unsigned char output[128];
    uLongf compressed_size = sizeof(compressed);
    uLongf output_size = sizeof(output);

    if (compress(compressed, &compressed_size, input, sizeof(input)) != Z_OK) {
        return 1;
    }
    if (uncompress(output, &output_size, compressed, compressed_size) != Z_OK) {
        return 2;
    }
    if (output_size != sizeof(input) || memcmp(output, input, sizeof(input)) != 0) {
        return 3;
    }
    printf("zlib %s roundtrip: %lu -> %lu bytes\n", zlibVersion(), (unsigned long)sizeof(input), (unsigned long)compressed_size);
    return 0;
}
