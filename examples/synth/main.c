/* tiny synth: a hexwave chord rendered to wav — zero dependencies beyond two pins */
#include <stdio.h>
#include <stdlib.h>
#include <math.h>

#define STB_HEXWAVE_IMPLEMENTATION
#include "stb_hexwave.h"
#define DR_WAV_IMPLEMENTATION
#include "dr_wav.h"

int main(void) {
    const int rate = 44100;
    const int seconds = 2;
    const int n = rate * seconds;
    float *mix = calloc(n, sizeof(float));

    hexwave_init(32, 16, NULL);
    float freqs[3] = { 220.0f, 277.18f, 329.63f };  /* A3 C#4 E4 — A major */
    static float voice[4096];
    for (int v = 0; v < 3; v++) {
        HexWave hex;
        hexwave_create(&hex, 1, 0.5f, 0.5f, 0.0f);
        int pos = 0;
        while (pos < n) {
            int chunk = n - pos < 4096 ? n - pos : 4096;
            hexwave_generate_samples(voice, chunk, &hex, freqs[v] / (float)rate);
            for (int i = 0; i < chunk; i++) mix[pos + i] += voice[i] / 3.0f;
            pos += chunk;
        }
    }

    /* simple envelope + convert to s16 */
    short *pcm = malloc(n * sizeof(short));
    for (int i = 0; i < n; i++) {
        float t = (float)i / n;
        float env = t < 0.05f ? t / 0.05f : (1.0f - t) / 0.95f;
        float s = mix[i] * env * 0.8f;
        if (s > 1.0f) s = 1.0f;
        if (s < -1.0f) s = -1.0f;
        pcm[i] = (short)(s * 32000.0f);
    }

    drwav_data_format fmt = {0};
    fmt.container = drwav_container_riff;
    fmt.format = DR_WAVE_FORMAT_PCM;
    fmt.channels = 1;
    fmt.sampleRate = rate;
    fmt.bitsPerSample = 16;
    drwav wav;
    if (!drwav_init_file_write(&wav, "chord.wav", &fmt, NULL)) {
        fprintf(stderr, "cannot open chord.wav\n");
        return 1;
    }
    drwav_write_pcm_frames(&wav, n, pcm);
    drwav_uninit(&wav);
    printf("wrote chord.wav: %d frames, A-major triad, %ds\n", n, seconds);
    free(mix);
    free(pcm);
    return 0;
}
