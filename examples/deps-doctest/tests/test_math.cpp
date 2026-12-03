#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <doctest.h>

static int square(int x) { return x * x; }

TEST_CASE("squares") {
    CHECK(square(2) == 4);
    CHECK(square(-3) == 9);
}

TEST_CASE("zero") {
    CHECK(square(0) == 0);
}
