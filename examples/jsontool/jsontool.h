#ifndef JSONTOOL_H
#define JSONTOOL_H
#include <stddef.h>
int jsontool_get(const char *json_text, const char *key, char *out, size_t outlen);
const char *jsontool_read_file(const char *path, char *buf, size_t buflen);
#endif
