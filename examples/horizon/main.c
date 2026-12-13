/* Horizon: a tiny sunrise for an 80 x 24 terminal. No external assets or dependencies. */
#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <time.h>
#endif

enum { WIDTH = 76, HEIGHT = 21, SEA = 14, FRAMES = 96 };
typedef struct { unsigned rgb; char ink; } Pixel;

static Pixel scene(int x, int y, int t) {
    static const unsigned gradient[HEIGHT] = {
        0x100c31, 0x181041, 0x241651, 0x351660, 0x501b73, 0x61207e, 0x76217e,
        0x85207c, 0x9e278b, 0xac3088, 0xc23488, 0xc9428b, 0xe4578f, 0xff706a,
        0x922482, 0x672c84, 0x402680, 0x292265, 0x16205d, 0x151750, 0x101133
    };
    static const unsigned sun[] = {
        0xfffcca, 0xfff8b2, 0xffee84, 0xffdf62, 0xffca4e, 0xffb64a,
        0xff9a4f, 0xff8549, 0xff744b, 0xff5d4c, 0xff5457, 0xff445d, 0xff3775
    };
    /* Two columns per row keep the sun round in a monospace font. */
    int dx = x - 42, dy = (y - 14) * 4 + (t < 78 ? t / 3 : 26);
    int edge = x < WIDTH / 2 ? x : WIDTH - x - 1;

    /* Headlands and a lighthouse with a blinking beacon. */
    if ((y < SEA && y >= 11 + edge / 5) || (y >= SEA && edge < (17 - y) * 6))
        return (Pixel){0x100d2b, '#'};
    if (y == 7 && abs(x - 12) <= 1)
        return (Pixel){t % 24 < 12 ? 0xfffcaa : 0xff955a, '*'};
    if (y == 6 && abs(x - 12) <= 1)
        return (Pixel){0x100d2b, '^'};
    if (y >= 8 && y <= 13 && abs(x - 12) <= (y >= 11 ? 2 : 1))
        return (Pixel){x >= 13 && y % 2 ? 0xe84d6a : 0x100d2b, '|'};

    if (y >= SEA) {
        /* Break up the reflection with short horizontal, travelling ripples. */
        int wave = (x + y * 9 + t / 3) % (14 + y % 5);
        int offset = (y * 3 + t / 4) % 5 - 2;
        if (abs(dx + offset) < 11 - (y - SEA) && wave > 3)
            return (Pixel){y < 16 ? 0xffb460 : y < 18 ? 0xff6760 : 0xdc4080, '='};
        if (wave < (y % 4) + 2)
            return (Pixel){y < 17 ? 0xc654a2 : 0x3458aa, '~'};
        return (Pixel){gradient[y], '-'};
    }
    if (abs(x - 4) <= 4 * (y - 8) || abs(x - 69) <= 3 * (y - 7))
        return (Pixel){0x241844, '^'};
    if (abs(x - 21) <= 3 * (y - 9) || abs(x - 58) <= 3 * (y - 10))
        return (Pixel){0x5c2865, '+'};
    if (4 * dx * dx + dy * dy <= 25 * 25 && (y < 9 || y % 2 == 0))
        return (Pixel){sun[(dy + 25) / 4], '@'};
    if (y < 6 && (x * 19 + y * y * 7) % 47 == 3)
        return (Pixel){(x + t) % 32 < 9 ? 0xffefcf : 0xa863b4, '*'};
    return (Pixel){gradient[y], ' '};
}

static void draw(int t, int color) {
    for (int y = 0; y < HEIGHT; ++y) {
        unsigned last = 0;
        for (int x = 0; x < WIDTH; ++x) {
            Pixel p = scene(x, y, t);
            if (color && (x == 0 || p.rgb != last)) {
                printf("\033[48;2;%u;%u;%um", p.rgb >> 16, (p.rgb >> 8) & 255, p.rgb & 255);
                last = p.rgb;
            }
            putchar(color ? ' ' : p.ink);
        }
        puts(color ? "\033[0m" : "");
    }
    fflush(stdout);
}

int main(int argc, char **argv) {
    int animate = argc == 2 && strcmp(argv[1], "--animate") == 0;
    int color = animate || (argc == 2 && strcmp(argv[1], "--color") == 0);
    if (argc != 1 && !color) {
        puts("usage: horizon [--color | --animate]");
        return argc == 2 && strcmp(argv[1], "--help") == 0 ? 0 : 2;
    }
#ifdef _WIN32
    HANDLE out = GetStdHandle(STD_OUTPUT_HANDLE);
    DWORD mode;
    int console = color && GetConsoleMode(out, &mode);
    if (console && !SetConsoleMode(out, mode | ENABLE_VIRTUAL_TERMINAL_PROCESSING)) {
        fputs("Color needs a terminal with ANSI support. Try without flags.\n", stderr);
        return 1;
    }
#endif
    for (int t = animate ? 0 : FRAMES - 1; t < FRAMES; ++t) {
        if (animate && t > 0) {
#ifdef _WIN32
            Sleep(60);
#else
            nanosleep(&(struct timespec){0, 60000000}, NULL);
#endif
            printf("\033[%dA", HEIGHT);
        }
        draw(t, color);
    }
#ifdef _WIN32
    if (console) SetConsoleMode(out, mode);
#endif
    return 0;
}
