cmake_minimum_required(VERSION 3.20)
project(clap-vcpkg-manifest-fmt CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(fmt CONFIG REQUIRED)

add_executable(fmt-manifest main.cpp)
target_link_libraries(fmt-manifest PRIVATE fmt::fmt)

enable_testing()
add_test(NAME fmt-manifest COMMAND fmt-manifest)
