#!/usr/bin/env python3
"""Compile-and-link-verify every curated pin end to end.

For each registry entry: fresh temp project, `clap add <pin>`, then build a
smoke program that includes the pin's canonical header the way a user would —
with the implementation-define the library contract requires. A pin that does
not compile AND LINK through zig is not a pin; it is a liability.

Usage: python3 scripts/verify_registry.py [pin ...]   (default: all)
"""

import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from clap_compiler.cli import CURATED_DEPENDENCIES, _include_usage_hint  # noqa: E402

# per-pin contract knowledge: implementation define + language + whether the
# smoke provides its own main
PIN_CONTRACT = {
    "doctest": {"define": "DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN", "cpp": True, "own_main": False},
    "flecs": {
        "header": "flecs.h",
        "body": [
            "typedef struct { float v; } Answer;",
            "int main(void) {",
            "    ecs_world_t *world = ecs_init();",
            "    ECS_COMPONENT(world, Answer);",
            "    ecs_entity_t e = ecs_new(world);",
            "    ecs_set(world, e, Answer, { 42.0f });",
            "    const Answer *a = ecs_get(world, e, Answer);",
            "    int ok = a && a->v == 42.0f;",
            "    ecs_fini(world);",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "fmt": {
        "cpp": True,
        "header": "fmt/format.h",
        "preincludes": ["string.h"],
        "body": [
            "int main() {",
            '    std::string s = fmt::format("answer-{}", 42);',
            '    return s == "answer-42" ? 0 : 1;',
            "}",
        ],
    },
    "double-conversion": {
        "cpp": True,
        "header": "double-conversion/double-conversion.h",
        "body": [
            "int main() {",
            "    double_conversion::StringToDoubleConverter conv(0, 0, 0, \"inf\", \"nan\");",
            "    int len = 0;",
            "    double v = conv.StringToDouble(\"3.14159\", 7, &len);",
            "    return (v > 3.14 && v < 3.15) ? 0 : 1;",
            "}",
        ],
    },
    "fastnoiselite": {"cpp": True},
    "nlohmann-json": {"cpp": True},
    "argparse": {"cpp": True},
    "stb-image": {
        "define": "STB_IMAGE_IMPLEMENTATION",
        "preincludes": ["stdlib.h"],
        "body": [
            "static const unsigned char png[79] = { 137,80,78,71,13,10,26,10,0,0,0,13,73,72,68,82,0,0,0,2,0,0,0,2,8,2,0,0,0,253,212,154,115,0,0,0,22,73,68,65,84,120,156,99,248,207,192,192,240,159,129,129,129,225,191,150,150,22,0,26,240,3,124,246,177,135,10,0,0,0,0,73,69,78,68,174,66,96,130 };",
            "int main(void) {",
            "    int w = 0, h = 0, ch = 0;",
            "    unsigned char *px = stbi_load_from_memory(png, sizeof(png), &w, &h, &ch, 3);",
            "    if (!px) return 2;",
            "    int ok = w == 2 && h == 2;",
            "    ok = ok && px[9] == 42 && px[10] == 42 && px[11] == 42;",
            "    free(px);",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "stb-image-write": {
        "define": "STB_IMAGE_WRITE_IMPLEMENTATION",
        "preincludes": ["stdlib.h"],
        "body": [
            "int main(void) {",
            "    unsigned char px[12] = { 255, 0, 0, 0, 255, 0, 0, 0, 255, 42, 42, 42 };",
            "    int len = 0;",
            "    unsigned char *png = stbi_write_png_to_mem(px, 0, 2, 2, 3, &len);",
            "    int ok = png && len > 8 && png[1] == 'P' && png[2] == 'N' && png[3] == 'G';",
            "    free(png);",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "stb-truetype": {"define": "STB_TRUETYPE_IMPLEMENTATION"},
    "stb-ds": {
        "define": "STB_DS_IMPLEMENTATION",
        "preincludes": ["stdlib.h", "string.h"],
        "body": [
            "int main(void) {",
            "    struct { int key; int value; } *map = 0;",
            "    hmput(map, 1, 42);",
            "    int got = hmget(map, 1);",
            "    hmfree(map);",
            "    return got == 42 ? 0 : 1;",
            "}",
        ],
    },
    "stb-rect-pack": {
        "define": "STB_RECT_PACK_IMPLEMENTATION",
        "body": [
            "int main(void) {",
            "    stbrp_context ctx;",
            "    stbrp_node nodes[16];",
            "    stbrp_init_target(&ctx, 64, 64, nodes, 16);",
            "    stbrp_rect r = { 0, 20, 20, 0, 0, 0, 0, 0, 0 };",
            "    r.w = 20; r.h = 20;",
            "    return stbrp_pack_rects(&ctx, &r, 1) == 1 && r.was_packed ? 0 : 1;",
            "}",
        ],
    },
    "stb-perlin": {
        "define": "STB_PERLIN_IMPLEMENTATION",
        "preincludes": ["math.h"],
        "body": [
            "int main(void) {",
            "    float a = stb_perlin_noise3(1.5f, 2.5f, 3.5f, 0, 0, 0);",
            "    float b = stb_perlin_noise3(1.5f, 2.5f, 3.5f, 0, 0, 0);",
            "    return (a == b && fabsf(a) <= 1.0f) ? 0 : 1;",
            "}",
        ],
    },
    "stb-c-lexer": {
        "define": "STB_C_LEXER_IMPLEMENTATION",
        "preincludes": ["string.h"],
        "body": [
            "int main(void) {",
            '    const char *text = "answer 42";',
            "    char store[256];",
            "    stb_lexer lex;",
            "    // documented contract: a non-NULL end pointer is only legal with",
            "    // STB_C_LEX_USE_STDLIB configured off — with the default config it",
            "    // yields parse errors forever. NUL-terminated input takes NULL.",
            "    stb_c_lexer_init(&lex, text, NULL, store, sizeof(store));",
            "    long got = -1;",
            "    while (stb_c_lexer_get_token(&lex)) {",
            "        if (lex.token == CLEX_parse_error) return 3;",
            "        if (lex.token == CLEX_intlit) { got = lex.int_number; break; }",
            "    }",
            "    return got == 42 ? 0 : 1;",
            "}",
        ],
    },
    "stb-easy-font": {
        "define": "STB_EASY_FONT_IMPLEMENTATION",
        "body": [
            "int main(void) {",
            "    char buf[4096];",
            '    int quads = stb_easy_font_print(0, 0, "42", 0, buf, sizeof(buf));',
            "    return quads > 0 ? 0 : 1;",
            "}",
        ],
    },
    "stb-dxt": {
        "define": "STB_DXT_IMPLEMENTATION",
        "preincludes": ["string.h"],
        "body": [
            "int main(void) {",
            "    unsigned char block[64];",
            "    memset(block, 128, sizeof(block));",
            "    unsigned char out[16] = { 0 };",
            "    stb_compress_dxt_block(out, block, 0, STB_DXT_HIGHQUAL);",
            "    int nonzero = 0;",
            "    for (int i = 0; i < 8; i++) nonzero |= out[i];",
            "    return nonzero ? 0 : 1;",
            "}",
        ],
    },
    "stb-connected-components": {
        "define": "STB_CONNECTED_COMPONENTS_IMPLEMENTATION",
        "body": [
            "#include <stdlib.h>",
            "int main(void) {",
            "    unsigned char map[64 * 64] = {0};",
            "    for (int y = 0; y < 64; y++) if (y != 3) map[y * 64 + 32] = 1;",
            "    stbcc_grid *g = (stbcc_grid *)malloc(stbcc_grid_sizeof());",
            "    stbcc_init_grid(g, map, 64, 64);",
            "    int before = stbcc_query_grid_node_connection(g, 0, 0, 63, 63);",
            "    stbcc_update_grid(g, 32, 3, 1);",
            "    int after = stbcc_query_grid_node_connection(g, 0, 0, 63, 63);",
            "    free(g);",
            "    return before == 1 && after == 0 ? 0 : 1;",
            "}",
        ],
    },
    "stb-leakcheck": {"define": "STB_LEAKCHECK_IMPLEMENTATION"},
    "stb-divide": {
        "define": "STB_DIVIDE_IMPLEMENTATION",
        "body": [
            "int main(void) {",
            "    return stb_div_floor(-7, 2) == -4 && stb_mod_floor(-7, 2) == 1 ? 0 : 1;",
            "}",
        ],
    },
    "logc": {"body": [
        "int main(void) {",
        "    log_info(\"verification\");",
        "    return 0;",
        "}",
    ]},
    "cmp": {"body": [
        "int main(void) {",
        "    return cmp_version() == 0 ? 1 : 0;",
        "}",
    ]},
    "stb-hexwave": {"define": "STB_HEXWAVE_IMPLEMENTATION"},
    "dr-mp3": {"define": "DR_MP3_IMPLEMENTATION"},
    "dr-flac": {"define": "DR_FLAC_IMPLEMENTATION"},
    "dr-wav": {
        "define": "DR_WAV_IMPLEMENTATION",
        "preincludes": ["string.h"],
        "body": [
            "int main(void) {",
            "    unsigned char wav[46] = {",
            "        'R','I','F','F', 38,0,0,0, 'W','A','V','E',",
            "        'f','m','t',' ', 16,0,0,0, 1,0, 1,0,",
            "        0x40,0x1f,0,0, 0x80,0x3e,0,0, 2,0, 16,0,",
            "        'd','a','t','a', 2,0,0,0, 42,0",
            "    };",
            "    drwav w;",
            "    if (!drwav_init_memory(&w, wav, sizeof(wav), 0)) return 2;",
            "    int ok = w.channels == 1 && w.sampleRate == 8000;",
            "    drwav_int16 frame[1] = { 0 };",
            "    drwav_uint64 read = drwav_read_pcm_frames_s16(&w, 1, frame);",
            "    ok = ok && read == 1 && frame[0] == 42;",
            "    drwav_uninit(&w);",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "md4c": {"body": [
        "#include <string.h>",
        "static int headers = 0;",
        "static int enter_block(MD_BLOCKTYPE type, void* detail, void* userdata) {",
        "    (void)detail; (void)userdata;",
        "    if (type == MD_BLOCK_H) headers++;",
        "    return 0;",
        "}",
        "static int noop_i(int t, void* d, void* u) { (void)t; (void)d; (void)u; return 0; }",
        "static int text_cb(MD_TEXTTYPE type, const MD_CHAR* text, MD_SIZE size, void* userdata) {",
        "    (void)type; (void)text; (void)size; (void)userdata;",
        "    return 0;",
        "}",
        "int main() {",
        '    const char* doc = "# Title\\n\\n## Section\\n\\nplain text\\n";',
        "    MD_PARSER parser = {0, 0, enter_block, (int (*)(MD_BLOCKTYPE, void*, void*))noop_i,",
        "        (int (*)(MD_SPANTYPE, void*, void*))noop_i, (int (*)(MD_SPANTYPE, void*, void*))noop_i, text_cb, NULL, NULL};",
        "    int rc = md_parse(doc, (MD_SIZE)strlen(doc), &parser, NULL);",
        "    return (rc == 0 && headers == 2) ? 0 : 1;",
        "}",
    ]},
    "mbedtls": {"body": [
        "int main(void) {",
        "    unsigned char out[32];",
        "    mbedtls_sha256_context ctx;",
        "    mbedtls_sha256_init(&ctx);",
        "    mbedtls_sha256_starts(&ctx, 0);",
        "    mbedtls_sha256_update(&ctx, (const unsigned char *)\"abc\", 3);",
        "    mbedtls_sha256_finish(&ctx, out);",
        "    mbedtls_sha256_free(&ctx);",
        "    return out[0] == 0xba ? 0 : 1;",
        "}",
    ], "header": "mbedtls/sha256.h"},
        "whereami": {"body": [
        "int main(void) {",
        "    int len = wai_getExecutablePath(0, 0, 0);",
        "    if (len <= 0) return 1;",
        "    char buf[4096]; int dlen = 0;",
        "    wai_getExecutablePath(buf, sizeof(buf), &dlen);",
        "    return buf[0] != 0 && dlen > 0 && dlen <= len ? 0 : 1;",
        "}",
    ], "header": "whereami.h"},
    "xxhash": {
        "header": "xxhash.h",
        "body": [
            "#include <stdio.h>",
            "int main(void) {",
            '    XXH64_hash_t h = XXH64("abc", 3, 0);',
            "    if (h != 0x44bc2cf5ad770999ULL) return 1;",
            '    printf("xxh64-ok\\n");',
            "    return 0;",
            "}",
        ],
    },
    "wyhash": {
        "header": "wyhash.h",
        "preincludes": ["stdint.h"],
        "body": [
            "#include <stdio.h>",
            "int main(void) {",
            '    if (wyhash("", 0, 0, _wyp) == 0) return 1;',
            "    uint64_t s1 = 7, s2 = 7;",
            "    if (wyrand(&s1) != wyrand(&s2)) return 1;",
            '    printf("wyhash-ok\\n");',
            "    return 0;",
            "}",
        ],
    },
    "libyaml": {
        "header": "yaml.h",
        "preincludes": ["string.h"],
        "body": [
            "#include <stdio.h>",
            "int main(void) {",
            '    const char *doc = "answer: 42\\n";',
            "    yaml_parser_t parser;",
            "    yaml_event_t event;",
            "    if (!yaml_parser_initialize(&parser)) return 1;",
            "    yaml_parser_set_input_string(&parser, (const unsigned char *)doc, strlen(doc));",
            "    int found = 0, end = 0;",
            "    while (!end) {",
            "        if (!yaml_parser_parse(&parser, &event)) return 2;",
            "        int type = event.type;",
            "        if (type == YAML_SCALAR_EVENT) {",
            "            const char *val = (const char *)event.data.scalar.value;",
            '            if (strcmp(val, "42") == 0) found = 1;',
            "        }",
            "        if (type == YAML_STREAM_END_EVENT) end = 1;",
            "        yaml_event_delete(&event);",
            "    }",
            "    yaml_parser_delete(&parser);",
            '    printf("yaml-ok\\n");',
            "    return found ? 0 : 3;",
            "}",
        ],
    },
    "lua": {
        "header": "lua.h",
        "body": [
            "#include <stdio.h>",
            "#include <lauxlib.h>",
            "#include <lualib.h>",
            "int main(void) {",
            "    lua_State *L = luaL_newstate();",
            "    if (!L) return 1;",
            "    luaL_openlibs(L);",
            "    if (luaL_dostring(L, \"return 19 + 23\") != LUA_OK) return 2;",
            "    int answer = (int)lua_tointeger(L, -1);",
            "    lua_close(L);",
            "    printf(\"lua-ok-%d\\n\", answer);",
            "    return answer == 42 ? 0 : 3;",
            "}",
        ],
    },
    "lz4": {
        "header": "lz4.h",
        "body": [
            "#include <stdio.h>",
            "#include <string.h>",
            "int main(void) {",
            '    const char *msg = "lz4-roundtrip";',
            "    char packed[128], back[128];",
            "    int n = LZ4_compress_default(msg, packed, (int)strlen(msg) + 1, sizeof packed);",
            "    if (n <= 0) return 1;",
            "    int d = LZ4_decompress_safe(packed, back, n, sizeof back);",
            "    if (d != (int)strlen(msg) + 1 || strcmp(msg, back) != 0) return 2;",
            '    printf("lz4-ok\\n");',
            "    return 0;",
            "}",
        ],
    },
    "zstd": {
        "header": "zstd.h",
        "body": [
            "#include <stdio.h>",
            "#include <string.h>",
            "int main(void) {",
            '    const char *msg = "zstd-roundtrip-payload";',
            "    size_t len = strlen(msg) + 1;",
            "    char packed[256], back[256];",
            "    size_t n = ZSTD_compress(packed, sizeof packed, msg, len, 3);",
            "    if (ZSTD_isError(n)) return 1;",
            "    size_t d = ZSTD_decompress(back, sizeof back, packed, n);",
            "    if (ZSTD_isError(d) || d != len || memcmp(msg, back, len) != 0) return 2;",
            '    printf("zstd-ok\\n");',
            "    return 0;",
            "}",
        ],
    },
    "utf8proc": {
        "header": "utf8proc.h",
        "body": [
            "#include <stdio.h>",
            "#include <stdlib.h>",
            "int main(void) {",
            "    if (utf8proc_toupper(0xE4) != 0xC4) return 1;",
            "    const utf8proc_uint8_t in[] = {0x65, 0xCC, 0x81, 0};",
            "    utf8proc_uint8_t *out = utf8proc_NFC(in);",
            "    if (!out || out[0] != 0xC3 || out[1] != 0xA9 || out[2] != 0) return 2;",
            "    free(out);",
            '    printf("utf8proc-ok\\n");',
            "    return 0;",
            "}",
        ],
    },
    "quickjs": {
        "header": "quickjs.h",
        "body": [
            "#include <stdio.h>",
            "int main(void) {",
            "    JSRuntime *rt = JS_NewRuntime();",
            "    if (!rt) return 1;",
            "    JSContext *ctx = JS_NewContext(rt);",
            "    if (!ctx) return 2;",
            '    JSValue v = JS_Eval(ctx, "40+2", 4, "t.js", 0);',
            "    int32_t r = -1;",
            "    JS_ToInt32(ctx, &r, v);",
            "    JS_FreeValue(ctx, v);",
            "    JS_FreeContext(ctx);",
            "    JS_FreeRuntime(rt);",
            '    printf("js-answer=%d\\n", r);',
            "    return r == 42 ? 0 : 3;",
            "}",
        ],
    },
    "tomlc99": {
        "header": "toml.h",
        "body": [
            "#include <stdio.h>",
            "int main(void) {",
            "    char errbuf[64];",
            '    toml_table_t *conf = toml_parse("[server]\\nport = 8080\\n", errbuf, sizeof errbuf);',
            "    if (!conf) return 1;",
            '    toml_table_t *srv = toml_table_in(conf, "server");',
            '    toml_datum_t port = srv ? toml_int_in(srv, "port") : (toml_datum_t){0};',
            "    if (!port.ok || port.u.i != 8080) return 2;",
            '    printf("toml-port=%ld\\n", (long)port.u.i);',
            "    toml_free(conf);",
            "    return 0;",
            "}",
        ],
    },
    "tinyxml2": {
        "cpp": True,
        "header": "tinyxml2.h",
        "body": [
            "int main() {",
            "    tinyxml2::XMLDocument doc;",
            "    if (doc.Parse(\"<r><a value='42'/></r>\") != tinyxml2::XML_SUCCESS) return 1;",
            "    int v = -1;",
            "    doc.FirstChildElement(\"r\")->FirstChildElement(\"a\")->QueryIntAttribute(\"value\", &v);",
            "    return v == 42 ? 0 : 2;",
            "}",
        ],
    },
    "handmademath": {
        "cpp": True,
        "header": "HandmadeMath.h",
        "body": [
            "int main() {",
            "    HMM_Vec3 a = { 1.0f, 2.0f, 3.0f };",
            "    HMM_Vec3 b = { 4.0f, 5.0f, 6.0f };",
            "    float d = HMM_DotV3(a, b);",
            "    HMM_Mat4 m = HMM_Translate(HMM_V3(1.0f, 2.0f, 3.0f));",
            "    HMM_Vec4 p = HMM_MulM4V4(m, HMM_V4(0.0f, 0.0f, 0.0f, 1.0f));",
            "    return (d == 32.0f && p.X == 1.0f && p.Z == 3.0f) ? 0 : 1;",
            "}",
        ],
    },
    "par-shapes": {
        "define": "PAR_SHAPES_IMPLEMENTATION",
        "header": "par_shapes.h",
        "body": [
            "int main(void) {",
            "    par_shapes_mesh* sphere = par_shapes_create_subdivided_sphere(3);",
            "    if (!sphere) return 1;",
            "    int ok = sphere->npoints == 642 && sphere->ntriangles == 1280;",
            "    float nx = sphere->normals[0], ny = sphere->normals[1], nz = sphere->normals[2];",
            "    float len = nx * nx + ny * ny + nz * nz;",
            "    ok = ok && len > 0.99f && len < 1.01f;",
            "    par_shapes_free_mesh(sphere);",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "tomlplusplus": {
        "cpp": True,
        "header": "toml++/toml.hpp",
        "preincludes": ["string"],
        "body": [
            "int main() {",
            "    auto tbl = toml::parse(\"answer = 42\\nname = \\\"clap\\\"\");",
            "    int answer = tbl[\"answer\"].value_or(0);",
            "    std::string name = tbl[\"name\"].value_or(\"\");",
            "    return (answer == 42 && name == \"clap\") ? 0 : 1;",
            "}",
        ],
    },
    "fast-obj": {
        "define": "FAST_OBJ_IMPLEMENTATION",
        "header": "fast_obj.h",
        "preincludes": ["stdio.h", "stdlib.h"],
        "body": [
            "int main(void) {",
            "    FILE* f = fopen(\"cube.obj\", \"w\");",
            "    if (!f) return 1;",
            "    fputs(\"v 0 0 0\\nv 1 0 0\\nv 1 1 0\\nv 0 1 0\\nf 1 2 3\\nf 1 3 4\\n\", f);",
            "    fclose(f);",
            "    fastObjMesh* mesh = fast_obj_read(\"cube.obj\");",
            "    if (!mesh) return 1;",
            "    int ok = mesh->position_count == 5 && mesh->face_count == 2;",
            "    fast_obj_destroy(mesh);",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "inih": {
        "header": "ini.h",
        "body": [
            "#include <stdlib.h>",
            "#include <string.h>",
            "static int handler(void *user, const char *section, const char *name, const char *value) {",
            "    int *out = (int *)user;",
            '    if (strcmp(section, "answer") == 0 && strcmp(name, "value") == 0) *out = atoi(value);',
            "    return 1;",
            "}",
            "int main(void) {",
            "    int got = -1;",
            '    ini_parse_string("[answer]\\nvalue = 42\\n", handler, &got);',
            "    return got == 42 ? 0 : 1;",
            "}",
        ],
    },
    "tinyobjloader": {
        "cpp": True,
        "header": "tiny_obj_loader.h",
        "body": [
            "#include <cstdio>",
            "#include <sstream>",
            "#include <string>",
            "int main() {",
            '    std::string obj = "v 0 0 0\\nv 1 0 0\\nv 0 1 0\\nf 1 2 3\\n";',
            "    tinyobj::attrib_t attrib;",
            "    std::vector<tinyobj::shape_t> shapes;",
            "    std::vector<tinyobj::material_t> materials;",
            "    std::string warn, err;",
            "    std::istringstream in(obj);",
            "    if (!tinyobj::LoadObj(&attrib, &shapes, &materials, &warn, &err, &in)) return 1;",
            "    if (attrib.vertices.size() != 9 || shapes.size() != 1) return 2;",
            '    printf("obj-ok\\n");',
            "    return 0;",
            "}",
        ],
    },
"zip": {"body": [
        "int main(void) {",
        "    struct zip_t *z = zip_open(\"verify.zip\", ZIP_DEFAULT_COMPRESSION_LEVEL, 'w');",
        "    if (!z) return 1;",
        "    zip_entry_open(z, \"a.txt\");",
        "    zip_entry_write(z, \"x\", 1);",
        "    zip_entry_close(z);",
        "    zip_close(z);",
        "    return 0;",
        "}",
    ], "header": "zip.h"},
    "optparse": {"define": "OPTPARSE_IMPLEMENTATION", "body": [
        "int main(void) {",
        "    char a0[] = \"prog\", a1[] = \"--count\", a2[] = \"42\", a3[] = \"-v\";",
        "    char *argv[] = {a0, a1, a2, a3, 0};",
        "    struct optparse_long lo[] = {{\"count\", 'c', OPTPARSE_REQUIRED}, {\"verbose\", 'v', OPTPARSE_NONE}, {0}};",
        "    struct optparse o; optparse_init(&o, argv);",
        "    int v = 0; char *c = 0; int opt;",
        "    while ((opt = optparse_long(&o, lo, 0)) != -1) {",
        "        if (opt == 'v') v = 1; else if (opt == 'c') c = o.optarg;",
        "    }",
        "    return v && c && c[0] == '4' && c[1] == '2' ? 0 : 1;",
        "}",
    ], "header": "optparse.h"},
    "picohttpparser": {"body": [
        "int main(void) {",
        "    const char *req = \"GET / HTTP/1.1\\r\\n\\r\\n\";",
        "    const char *method; size_t ml; const char *path; size_t pl;",
        "    int mv; struct phr_header h[4]; size_t nh = 4;",
        "    return phr_parse_request(req, 19, &method, &ml, &path, &pl, &mv, h, &nh, 0) > 0 ? 0 : 1;",
        "}",
    ], "header": "picohttpparser.h"},
    "sokol-time": {"define": "SOKOL_IMPL", "body": [
        "int main(void) {",
        "    stm_setup();",
        "    unsigned long long t0 = stm_now();",
        "    unsigned long long t1 = stm_now();",
        "    return stm_diff(t1, t0) >= 0 ? 0 : 1;",
        "}",
    ], "header": "sokol_time.h"},
    "cpp-httplib": {
        "cpp": True,
        "header": "httplib.h",
        "body": [
            "#include <thread>",
            "int main() {",
            "    httplib::Server svr;",
            "    svr.Get(\"/a\", [](const httplib::Request &, httplib::Response &res) { res.set_content(\"ok42\", \"text/plain\"); });",
            "    int port = svr.bind_to_any_port(\"127.0.0.1\");",
            "    if (port <= 0) return 2;",
            "    std::thread t([&] { svr.listen_after_bind(); });",
            "    httplib::Client cli(\"127.0.0.1\", port);",
            "    auto res = cli.Get(\"/a\");",
            "    int ok = res && res->status == 200 && res->body == \"ok42\";",
            "    svr.stop();",
            "    t.join();",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "raylib": {
        "header": "raylib.h",
        "body": [
            "/* the pin compiles all eight raylib translation units including rglfw —",
            "   linking this object forces resolution of every windowing symbol, and",
            "   execution exercises the compiled library code itself (TextLength and",
            "   raymath live in the objects, no window needed). */",
            "int main(void) {",
            "    Vector2 v = { 21.0f, 2.0f };",
            "    if ((int)(v.x * v.y) != 42) return 1;",
            "    if (TextLength(\"raylib\") != 6) return 1;",
            "    return 0;",
            "}",
        ],
    },
    "glfw": {
        "header": "GLFW/glfw3.h",
        "body": [
            "/* the pin compiles glfw's real platform backends — linking forces",
            "   resolution of every windowing symbol; execution proves the version",
            "   API without needing a display (headless CI has none). */",
            "int main(void) {",
            "    const char* version = glfwGetVersionString();",
            "    if (!version || version[0] != '3') return 2;",
            "    (void)version;",
            "    return 0;",
            "}",
        ],
    },
    "volk": {
        "header": "volk.h",
        "body": [
            "/* the pin compiles volk.c and links it — execution loads the real",
            "   Vulkan driver at runtime (or proves its absence gracefully, but CI",
            "   hosts carry lavapipe) and queries the instance version. */",
            "int main(void) {",
            "    if (volkInitialize() != VK_SUCCESS) return 2;",
            "    uint32_t version = 0;",
            "    if (vkEnumerateInstanceVersion(&version) != VK_SUCCESS || version == 0) return 3;",
            "    return 0;",
            "}",
        ],
    },
    "vulkan-headers": {
        "header": "vulkan/vulkan_core.h",
        "body": [
            "/* header-only contract: the official Khronos types must compile and",
            "   their constants must carry the values the specification pins. */",
            "int main(void) {",
            "    VkApplicationInfo info;",
            "    info.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;",
            "    info.apiVersion = VK_API_VERSION_1_3;",
            "    return (info.sType == VK_STRUCTURE_TYPE_APPLICATION_INFO && info.apiVersion != 0) ? 0 : 2;",
            "}",
        ],
    },
    "imgui": {
        "cpp": True,
        "header": "imgui.h",
        "body": [
            "/* the pin compiles all five imgui translation units — linking this object",
            "   forces resolution of the whole core, and execution renders real frames",
            "   headless: no backend needed for geometry emission, which is exactly what",
            "   a renderer backend would consume. */",
            "int main() {",
            "    ImGui::CreateContext();",
            "    ImGuiIO& io = ImGui::GetIO();",
            "    io.DisplaySize = ImVec2(320.0f, 240.0f);",
            "    io.DeltaTime = 1.0f / 60.0f;",
            "    unsigned char* pixels = nullptr;",
            "    int width = 0, height = 0;",
            "    io.Fonts->GetTexDataAsAlpha8(&pixels, &width, &height);",
            "    if (!pixels || width <= 0 || height <= 0) return 2;",
            "    io.Fonts->SetTexID((ImTextureID)1);",
            "    // first frame establishes auto-fit sizes; the second emits real geometry",
            "    for (int frame = 0; frame < 2; frame++) {",
            "        ImGui::NewFrame();",
            "        ImGui::Begin(\"contract\");",
            "        ImGui::Button(\"answer\", ImVec2(42, 0));",
            "        ImGui::End();",
            "        ImGui::Render();",
            "    }",
            "    ImDrawData* data = ImGui::GetDrawData();",
            "    int valid = data && data->Valid && data->CmdListsCount >= 1 && data->TotalVtxCount > 0;",
            "    ImGui::DestroyContext();",
            "    return valid ? 0 : 1;",
            "}",
        ],
    },
    "sokol": {
        "header": "sokol_glue.h",
        "preamble": [
            "#define SOKOL_IMPL",
            "#define SOKOL_NO_ENTRY",
            "#include <sokol_app.h>",
            "#include <sokol_gfx.h>",
            "#include <sokol_time.h>",
            "#include <sokol_log.h>",
        ],
        "body": [
            "/* the full windowing+graphics implementation compiled into this object",
            "   forces resolution of every platform symbol at link time — the proof",
            "   that the zero-setup toolchain story holds. execution exercises",
            "   sokol_time because window creation needs a display headless hosts lack. */",
            "int main(void) {",
            "    stm_setup();",
            "    uint64_t t0 = stm_now();",
            "    volatile unsigned long spin = 0;",
            "    for (unsigned long i = 0; i < 50000; i++) spin += i;",
            "    double us = stm_us(stm_diff(stm_now(), t0));",
            "    (void)spin;",
            "    return (us >= 0.0 && us < 3600000000.0) ? 0 : 1;",
            "}",
        ],
    },
    "mongoose": {"body": [
        "int main(void) {",
        "    struct mg_mgr mgr;",
        "    mg_mgr_init(&mgr);",
        "    mg_mgr_free(&mgr);",
        "    return 0;",
        "}",
    ]},
    "monocypher": {"body": [
        "int main(void) {",
        "    uint8_t hash[32];",
        "    crypto_blake2b(hash, 32, (const uint8_t *)\"hello\", 5);",
        "    return hash[0] == 0x32 ? 0 : 1;",
        "}",
    ]},
    "vec": {"body": [
        "int main(void) {",
        "    vec_int_t v;",
        "    vec_init(&v);",
        "    vec_push(&v, 42);",
        "    int ok = v.data[0] == 42 ? 0 : 1;",
        "    vec_deinit(&v);",
        "    return ok;",
        "}",
    ]},
    "tinydir": {"body": [
        "int main(void) {",
        "    tinydir_dir dir;",
        "    if (tinydir_open(&dir, \".\") != 0) return 1;",
        "    int entries = 0;",
        "    while (dir.has_next) {",
        "        tinydir_file f;",
        "        if (tinydir_readfile(&dir, &f) != 0) return 2;",
        "        entries++;",
        "        tinydir_next(&dir);",
        "    }",
        "    tinydir_close(&dir);",
        "    return entries >= 2 ? 0 : 1;",
        "}",
    ], "header": "tinydir.h"},
    "tinyexpr": {"body": [
        "int main(void) {",
        "    return te_interp(\"3*7+21\", 0) == 42.0 ? 0 : 1;",
        "}",
    ]},
    "qoi": {
        "define": "QOI_IMPLEMENTATION",
        "preincludes": ["stdlib.h", "string.h"],
        "body": [
            "int main(void) {",
            "    unsigned char px[4 * 4] = { 255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 42, 42, 42, 255 };",
            "    qoi_desc desc;",
            "    desc.width = 2; desc.height = 2; desc.channels = 4; desc.colorspace = 0;",
            "    int enc_len = 0;",
            "    void *enc = qoi_encode(px, &desc, &enc_len);",
            "    if (!enc || enc_len <= 0) return 2;",
            "    int dec_channels = 0;",
            "    qoi_desc out_desc;",
            "    void *dec = qoi_decode(enc, enc_len, &out_desc, 4);",
            "    int ok = dec && out_desc.width == 2 && memcmp(dec, px, sizeof(px)) == 0;",
            "    free(enc); free(dec);",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "utf8": {"body": [
        "int main(void) {",
        "    return utf8len(\"h\\u00e9llo\") == 5 ? 0 : 1;",
        "}",
    ]},
    "utest": {"body": [
        "UTEST(arith, addition) { ASSERT_EQ(42, 19 + 23); }",
        "UTEST_MAIN()",
    ]},
    "greatest": {
        "body": [
            "TEST trivial(void) { ASSERT_EQ(42, 21 * 2); PASS(); }",
            "SUITE(arith) { RUN_TEST(trivial); }",
            "GREATEST_MAIN_DEFS();",
            "int main(int argc, char **argv) {",
            "    GREATEST_MAIN_BEGIN();",
            "    RUN_SUITE(arith);",
            "    GREATEST_MAIN_END();",
            "}",
        ],
    },
    "stb-vorbis": {"header": "stb_vorbis.c"},
    "miniaudio": {"define": "MINIAUDIO_IMPLEMENTATION"},
    "nuklear": {"define": "NK_IMPLEMENTATION"},
    "zlib": {
        "body": [
            "#include <string.h>",
            "int main(void) {",
            "    const char *msg = \"compress me compress me\";",
            "    unsigned long clen = compressBound(strlen(msg));",
            "    unsigned char out[256], back[256];",
            "    compress(out, &clen, (const unsigned char *)msg, strlen(msg));",
            "    unsigned long blen = sizeof(back);",
            "    uncompress(back, &blen, out, clen);",
            "    return memcmp(back, msg, strlen(msg)) == 0 ? 0 : 1;",
            "}",
        ],
    },
    "linenoise": {
        "body": [
            "int main(void) {",
            "    linenoiseHistoryAdd(\"smoke\");",
            "    linenoiseHistoryAdd(\"second\");",
            "    return 0;",
            "}",
        ],
    },
    "sds": {
        "body": [
            "#include <string.h>",
            "int main(void) {",
            "    sds s = sdsnew(\"hello\");",
            "    s = sdscat(s, \" world\");",
            "    int ok = strcmp(s, \"hello world\") == 0 && sdslen(s) == 11;",
            "    sdsfree(s);",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "khash": {
        "body": [
            "KHASH_MAP_INIT_INT(32, char)",
            "int main(void) {",
            "    khash_t(32) *h = kh_init(32);",
            "    int ret = 0;",
            "    khint_t k = kh_put(32, h, 42, &ret);",
            "    kh_val(h, k) = 7;",
            "    int found = kh_get(32, h, 42) != kh_end(h);",
            "    kh_destroy(32, h);",
            "    return found ? 0 : 1;",
            "}",
        ],
    },
    "base64": {
        "header": "b64.h",
        "preincludes": ["stddef.h", "stdlib.h"],
        "body": [
            "#include <string.h>",
            "int main(void) {",
            '    char *enc = b64_encode((const unsigned char *)"42", 2);',
            '    int ok = enc && strcmp(enc, "NDI=") == 0;',
            "    unsigned char *dec = enc ? b64_decode(enc, 4) : 0;",
            "    ok = ok && dec && dec[0] == '4' && dec[1] == '2';",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "yyjson": {
        "header": "yyjson.h",
        "preincludes": ["stdlib.h", "string.h"],
        "body": [
            "int main(void) {",
            '    const char *text = "{\\"answer\\": 42}";',
            "    yyjson_doc *doc = yyjson_read(text, strlen(text), 0);",
            "    if (!doc) return 2;",
            "    yyjson_val *root = yyjson_doc_get_root(doc);",
            '    int got = (int)yyjson_get_int(yyjson_obj_get(root, "answer"));',
            "    yyjson_doc_free(doc);",
            "    return got == 42 ? 0 : 1;",
            "}",
        ],
    },
    "argparse-c": {
        "header": "argparse.h",
        "preincludes": ["string.h"],
        "body": [
            "int main(void) {",
            "    int force = 0;",
            "    int num = 0;",
            "    const char *path = 0;",
            "    struct argparse_option options[] = {",
            '        OPT_BOOLEAN(\'f\', "force", &force, "force"),',
            '        OPT_INTEGER(\'n\', "num", &num, "num"),',
            '        OPT_STRING(\'p\', "path", &path, "path"),',
            "        OPT_END(),",
            "    };",
            "    struct argparse argparse;",
            "    argparse_init(&argparse, options, 0, 0);",
            '    const char *fake_argv[] = {"prog", "-f", "-n", "42", "--path", "x", 0};',
            "    int argc = 6;",
            "    argparse_parse(&argparse, argc, fake_argv);",
            "    if (force != 1) return 1;",
            "    if (num != 42) return 2;",
            '    if (!path || strcmp(path, "x") != 0) return 3;',
            "    return 0;",
            "}",
        ],
    },
    "cwalk": {
        "header": "cwalk.h",
        "preincludes": ["string.h"],
        "body": [
            "int main(void) {",
            "    char out[64];",
            '    size_t n = cwk_path_join("var/log", "app/../answer.txt", out, sizeof(out));',
            "// cwalk normalizes to the platform separator by design — the",
            "// expectation must be platform-aware or the contract tests the host, not the library",
            "#ifdef _WIN32",
            '    int ok = n > 0 && strcmp(out, "var\\\\log\\\\answer.txt") == 0;',
            "#else",
            '    int ok = n > 0 && strcmp(out, "var/log/answer.txt") == 0;',
            "#endif",
            "    const char *base = 0;",
            '    cwk_path_get_basename("/var/log/answer.txt", &base, &n);',
            '    ok = ok && base && strcmp(base, "answer.txt") == 0;',
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "cjson": {
        "header": "cJSON.h",
        "body": [
            "int main(void) {",
            '    cJSON *root = cJSON_Parse("{\\"answer\\": 42}");',
            "    if (!root) return 2;",
            '    cJSON *v = cJSON_GetObjectItemCaseSensitive(root, "answer");',
            "    int got = cJSON_IsNumber(v) ? (int)v->valuedouble : -1;",
            "    cJSON_Delete(root);",
            "    return got == 42 ? 0 : 1;",
            "}",
        ],
    },
    "parson": {
        "header": "parson.h",
        "body": [
            "int main(void) {",
            '    JSON_Value *root = json_parse_string("{\\"answer\\": 42}");',
            "    if (!root) return 2;",
            '    int got = (int)json_object_get_number(json_object(root), "answer");',
            "    json_value_free(root);",
            "    return got == 42 ? 0 : 1;",
            "}",
        ],
    },
    "spdlog": {
        "cpp": True,
        "header": "spdlog/spdlog.h",
        "body": [
            "int main() {",
            "    spdlog::set_level(spdlog::level::warn);",
            "    bool info_filtered = !spdlog::should_log(spdlog::level::info);",
            "    bool error_passes = spdlog::should_log(spdlog::level::err);",
            "    spdlog::info(\"filtered-away-{}\", 42);",
            "    return (info_filtered && error_passes) ? 0 : 1;",
            "}",
        ],
    },
    "sqlite": {
        "header": "sqlite3.h",
        "body": [
            "int main(void) {",
            "    sqlite3 *db = 0;",
            '    if (sqlite3_open(":memory:", &db) != SQLITE_OK) return 2;',
            '    char *err = 0;',
            '    sqlite3_exec(db, "CREATE TABLE t(v INTEGER); INSERT INTO t VALUES (42);", 0, 0, &err);',
            "    sqlite3_stmt *st = 0;",
            '    sqlite3_prepare_v2(db, "SELECT v FROM t", -1, &st, 0);',
            "    int got = -1;",
            "    if (sqlite3_step(st) == SQLITE_ROW) got = sqlite3_column_int(st, 0);",
            "    sqlite3_finalize(st);",
            "    sqlite3_close(db);",
            "    return got == 42 ? 0 : 1;",
            "}",
        ],
    },
    "termbox2": {
        "define": "TB_IMPL\n#define _XOPEN_SOURCE 600\n#define _DEFAULT_SOURCE",
        "preincludes": ["stdio.h", "stdlib.h", "fcntl.h", "string.h", "unistd.h", "sys/ioctl.h"],
        "body": [
            "int main(void) {",
            "    setenv(\"TERM\", \"xterm\", 1);",
            "    int fd = posix_openpt(O_RDWR);",
            "    if (fd < 0) return 2;",
            "    if (grantpt(fd) != 0 || unlockpt(fd) != 0) return 2;",
            "    char *name = ptsname(fd);",
            "    if (!name) return 2;",
            "    struct winsize ws;",
            "    memset(&ws, 0, sizeof(ws));",
            "    ws.ws_row = 24; ws.ws_col = 80;",
            "    ioctl(fd, TIOCSWINSZ, &ws);",
            "    int rc = tb_init_file(name);",
            "    if (rc != 0) return 3;",
            "    tb_print(0, 0, TB_DEFAULT, TB_DEFAULT, \"tbprobe\");",
            "    tb_present();",
            "    tb_shutdown();",
            "    int flags = fcntl(fd, F_GETFL, 0);",
            "    fcntl(fd, F_SETFL, flags | O_NONBLOCK);",
            "    usleep(100000);",
            "    char buf[4096];",
            "    ssize_t n = read(fd, buf, sizeof(buf) - 1);",
            "    close(fd);",
            "    if (n <= 0) return 1;",
            "    buf[n] = 0;",
            "    return strstr(buf, \"tbprobe\") ? 0 : 1;",
            "}",
        ],
    },
    "tiny-regex": {
        "header": "re.h",
        "body": [
            "int main(void) {",
            '    re_t re = re_compile("42");',
            '    int len = 0;',
            '    int idx = re_matchp(re, "the answer is 42", &len);',
            "    return (idx >= 0 && len == 2) ? 0 : 1;",
            "}",
        ],
    },
    "cglm": {
        "header": "cglm/cglm.h",
        "preincludes": ["math.h"],
        "body": [
            "int main(void) {",
            "    vec3 a = {1.0f, 2.0f, 3.0f};",
            "    vec3 b = {4.0f, 5.0f, 6.0f};",
            "    float d = glm_vec3_dot(a, b);",
            "    return d == 32.0f ? 0 : 1;",
            "}",
        ],
    },
    "uthash": {
        "header": "uthash.h",
        "preincludes": ["stdlib.h", "string.h"],
        "body": [
            "struct rec { int key; int value; UT_hash_handle hh; };",
            "int main(void) {",
            "    struct rec *table = 0;",
            "    struct rec *r = (struct rec *)malloc(sizeof(*r));",
            "    r->key = 1; r->value = 42;",
            "    HASH_ADD_INT(table, key, r);",
            "    struct rec *found = 0;",
            "    int key = 1;",
            "    HASH_FIND_INT(table, &key, found);",
            "    int ok = found && found->value == 42;",
            "    free(r);",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
    "cute-c2": {
        "define": "CUTE_C2_IMPLEMENTATION",
        "body": [
            "int main(void) {",
            "    c2Circle a = { { 0.0f, 0.0f }, 1.0f };",
            "    c2Circle b = { { 1.5f, 0.0f }, 1.0f };",
            "    c2Circle far = { { 100.0f, 0.0f }, 1.0f };",
            "    int hit = c2CircletoCircle(a, b);",
            "    int miss = c2CircletoCircle(a, far);",
            "    return (hit && !miss) ? 0 : 1;",
            "}",
        ],
    },
    "cgltf": {
        "define": "CGLTF_IMPLEMENTATION",
        "preincludes": ["string.h"],
        "body": [
            "int main(void) {",
            '    const char *gltf = "{\\"asset\\":{\\"version\\":\\"2.0\\"},\\"scene\\":0,\\"scenes\\":[{\\"name\\":\\"answer42\\"}]}";',
            "    cgltf_options opts = { 0 };",
            "    cgltf_data *data = 0;",
            "    cgltf_result r = cgltf_parse(&opts, gltf, strlen(gltf), &data);",
            "    if (r != cgltf_result_success || !data) return 2;",
            "    int ok = data->scenes_count == 1 && strcmp(data->scenes[0].name, \"answer42\") == 0;",
            "    cgltf_free(data);",
            "    return ok ? 0 : 1;",
            "}",
        ],
    },
}


def verify_pin(name: str, base: Path) -> tuple[bool, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).parents[1] / "src")
    contract = PIN_CONTRACT.get(name, {})
    cpp = contract.get("cpp", False)
    stem = "main.cpp" if cpp else "main.c"
    project = base / name
    project.mkdir()
    (project / "clap.toml").write_text(f'[project]\nname = "smoke"\nsources = ["{stem}"]\n')
    add = subprocess.run(
        [sys.executable, "-m", "clap_compiler", "add", name, str(project)],
        capture_output=True, text=True, timeout=300, env=env,
    )
    if add.returncode != 0:
        return False, f"add failed: {(add.stdout + add.stderr).strip().splitlines()[-1][:120]}"
    vendored = project / "vendor" / name
    hint = ""
    dep_entry = CURATED_DEPENDENCIES[name]
    include_base = vendored / dep_entry["include"] if dep_entry.get("include") else vendored
    if contract.get("header"):
        hint = contract["header"]
    else:
        hint = _include_usage_hint(include_base, name)
    if not hint:
        for root, _dirs, files in os.walk(include_base):
            for f in sorted(files):
                if f.endswith((".h", ".hpp")):
                    hint = f
                    break
            if hint:
                break
    if not hint:
        return False, "no header found in vendored tree"
    lines = []
    lines.extend(contract.get("preamble", []))
    if contract.get("define"):
        lines.append(f"#define {contract['define']}")
    for preinclude in contract.get("preincludes", []):
        lines.append(f"#include <{preinclude}>")
    lines.append(f"#include <{hint}>")
    if contract.get("body"):
        lines.extend(contract["body"])
    elif contract.get("own_main", True):
        lines.append("int main(void) { return 0; }" if not cpp else "int main() { return 0; }")
    (project / stem).write_text("\n".join(lines) + "\n")
    build_cmd = [sys.executable, "-m", "clap_compiler", "build", str(project)]
    target = os.environ.get("CLAP_REGISTRY_TARGET")
    if target:
        build_cmd += ["--target", target]
    build = subprocess.run(
        build_cmd,
        capture_output=True, text=True, timeout=600, env=env,
    )
    if build.returncode != 0:
        tail = (build.stdout + build.stderr).strip().splitlines()
        detail = next((line for line in tail if "error" in line.lower()), tail[-1] if tail else "?")
        return False, f"build failed: {detail[:140]}"
    # Contracts encode correctness in their exit code by design — compile-verify
    # alone would never exercise it. Execute whenever this host can run the
    # target: native directly, wasm through wasmtime. Anything else stays an
    # honest compile-verify and says so in the summary line.
    artifact = None
    runner = []
    target = os.environ.get("CLAP_REGISTRY_TARGET", "")
    if not target:
        candidate = project / "smoke"
        if candidate.is_file():
            artifact = candidate
    elif "wasm" in target:
        wasmtime = shutil.which("wasmtime")
        # raw --target names the artifact smoke.wasm; the -wasm infix belongs
        # to the --profile spelling, which the sweep does not use
        candidate = project / "smoke.wasm"
        if wasmtime and candidate.is_file():
            artifact = candidate
            runner = [wasmtime, "--dir", "."]
    elif target.startswith("x86_64-linux-musl") and platform.machine() == "x86_64":
        # a static musl x86_64 ELF runs directly on any x86_64 Linux host —
        # no emulator needed, and the linked libc is exactly the one under test
        candidate = project / "smoke"
        if candidate.is_file():
            artifact = candidate
    elif target.startswith("x86_64-windows"):
        # mingw-target console binaries run under wine64 — API emulation rather
        # than real Windows, but the binary under test is the exact PE artifact
        # a Windows user would receive, exercising the real mingw-linked runtime
        wine = shutil.which("wine64")
        candidate = project / "smoke.exe"
        if wine and candidate.is_file():
            artifact = candidate
            runner = [wine]
    elif target.startswith("aarch64-linux-musl") and platform.machine() == "x86_64":
        # static musl is the cross-run friendly shape: no loader lookup inside
        # qemu. Execute directly when binfmt_misc is registered, otherwise
        # through the qemu-aarch64 binary — mirroring clap's own cross-run logic.
        candidate = project / "smoke"
        if candidate.is_file():
            binfmt = Path("/proc/sys/fs/binfmt_misc/qemu-aarch64")
            qemu = shutil.which("qemu-aarch64")
            if binfmt.is_file() and "enabled" in binfmt.read_text(errors="replace"):
                artifact = candidate
            elif qemu:
                artifact = candidate
                runner = [qemu]
    if artifact is not None:
        try:
            run = subprocess.run(
                [*runner, str(artifact)], capture_output=True, timeout=120, cwd=project,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, f"contract execution error: {exc}"
        if run.returncode != 0:
            detail = (run.stdout + run.stderr).decode(errors="replace").strip().splitlines()
            tail = f" — {detail[-1][:80]}" if detail else ""
            return False, f"contract failed at runtime: exit {run.returncode}{tail}"
        return True, hint + " (compiled+executed)"
    return True, hint


def main() -> int:
    names = sys.argv[1:] or sorted(CURATED_DEPENDENCIES)
    failures = []
    skipped = []
    with tempfile.TemporaryDirectory(prefix="clap-registry-verify-") as tmp:
        for name in names:
            if name not in CURATED_DEPENDENCIES:
                print(f"skip {name}: not in registry")
                continue
            target = os.environ.get("CLAP_REGISTRY_TARGET", "")
            supported = CURATED_DEPENDENCIES[name].get("platforms")
            if target and supported:
                target_platform = "windows" if "windows" in target else ("macos" if "apple" in target or "darwin" in target or "macos" in target else "linux")
                if target_platform not in supported:
                    print(f"SKIP {name:<16} pin supports only {', '.join(supported)}", flush=True)
                    skipped.append(name)
                    continue
            try:
                ok, detail = verify_pin(name, Path(tmp))
            except subprocess.TimeoutExpired:
                ok, detail = False, "timeout"
            print(f"{'PASS' if ok else 'FAIL'} {name:<16} {detail}", flush=True)
            if not ok:
                failures.append(name)
    target_note = f" (target {os.environ['CLAP_REGISTRY_TARGET']})" if os.environ.get("CLAP_REGISTRY_TARGET") else ""
    total = len(names) - len(skipped)
    print(f"\n{total - len(failures)}/{total} pins compile-verify{target_note}" + (f" ({len(skipped)} skipped)" if skipped else ""))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
