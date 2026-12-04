#define STB_IMAGE_IMPLEMENTATION
#include <stb_image.h>
#include <stdio.h>

static const char ramp[] = " .:-=+*#%@";

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: asciiart <image>\n");
        return 2;
    }
    int width, height, channels;
    unsigned char *pixels = stbi_load(argv[1], &width, &height, &channels, 1);
    if (!pixels) {
        fprintf(stderr, "could not load %s: %s\n", argv[1], stbi_failure_reason());
        return 1;
    }
    /* characters are twice as tall as wide — squish vertically by 2 */
    int out_width = width > 100 ? 100 : width;
    int out_height = (int)((double)height / width * out_width * 0.5);
    if (out_height < 1) out_height = 1;
    for (int y = 0; y < out_height; y++) {
        for (int x = 0; x < out_width; x++) {
            int sx = (int)((double)x / out_width * width);
            int sy = (int)((double)y / out_height * height);
            unsigned char lum = pixels[sy * width + sx];
            putchar(ramp[lum * (int)(sizeof(ramp) - 2) / 255]);
        }
        putchar('\n');
    }
    stbi_image_free(pixels);
    return 0;
}
