#include <stdio.h>
#include <string.h>
#include <cJSON.h>
#include "jsontool.h"

int jsontool_get(const char *json_text, const char *key, char *out, size_t outlen) {
    cJSON *doc = cJSON_Parse(json_text);
    if (!doc) return -1;
    cJSON *item = cJSON_GetObjectItem(doc, key);
    int rc = -1;
    if (cJSON_IsNumber(item)) {
        snprintf(out, outlen, "%g", cJSON_GetNumberValue(item));
        rc = 0;
    } else if (cJSON_IsString(item)) {
        snprintf(out, outlen, "%s", cJSON_GetStringValue(item));
        rc = 0;
    } else if (cJSON_IsBool(item)) {
        snprintf(out, outlen, "%s", cJSON_IsTrue(item) ? "true" : "false");
        rc = 0;
    }
    cJSON_Delete(doc);
    return rc;
}

const char *jsontool_read_file(const char *path, char *buf, size_t buflen) {
    FILE *f = fopen(path, "rb");
    if (!f) return 0;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (n <= 0 || n >= (long)buflen) { fclose(f); return 0; }
    if (fread(buf, 1, (size_t)n, f) != (size_t)n) { fclose(f); return 0; }
    buf[n] = 0;
    fclose(f);
    return buf;
}
