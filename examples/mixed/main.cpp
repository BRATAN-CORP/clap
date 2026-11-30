#include <iostream>

extern "C" int answer(void);

int main() {
    std::cout << answer() << '\n';
    return 0;
}
