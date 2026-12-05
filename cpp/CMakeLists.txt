# Movetrics FDT client in C++17: the library, the sample client and the tests.
#
#   cmake -S cpp -B build && cmake --build build --config Release && ctest --test-dir build -C Release
#
# Windows (Visual Studio 2019 or later, or MinGW-w64), Linux (GCC 9+, Clang 10+) and macOS. No dependencies beyond
# the C++ standard library and the system's serial and socket APIs. The end-to-end test also needs Python 3.10+.

cmake_minimum_required(VERSION 3.16)
project(movetrics_fdt VERSION 0.4.1 LANGUAGES CXX)

if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    set(MOVETRICS_FDT_TOP_LEVEL ON)
else()
    set(MOVETRICS_FDT_TOP_LEVEL OFF)
endif()

option(MOVETRICS_FDT_BUILD_EXAMPLES "Build the sample client" ${MOVETRICS_FDT_TOP_LEVEL})
option(MOVETRICS_FDT_BUILD_TESTS "Build the tests" ${MOVETRICS_FDT_TOP_LEVEL})
option(MOVETRICS_FDT_WERROR "Treat compiler warnings as errors" OFF)
set(MOVETRICS_FDT_VECTORS "${CMAKE_CURRENT_SOURCE_DIR}/../vectors" CACHE PATH "The SDK's byte vectors (vectors/)")
set(MOVETRICS_FDT_PYTHON_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../python" CACHE PATH
    "The SDK's Python package, whose simulator the end-to-end test talks to")

function(movetrics_fdt_warnings target)
    if(MSVC)
        target_compile_options(${target} PRIVATE /W4 /permissive- /utf-8)
        target_compile_definitions(${target} PRIVATE _CRT_SECURE_NO_WARNINGS)
        if(MOVETRICS_FDT_WERROR)
            target_compile_options(${target} PRIVATE /WX)
        endif()
    else()
        target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic -Wshadow -Wconversion)
        if(MOVETRICS_FDT_WERROR)
            target_compile_options(${target} PRIVATE -Werror)
        endif()
    endif()
endfunction()

add_library(movetrics_fdt
    src/fdt.cpp
    src/client.cpp
    src/transport.cpp)
add_library(movetrics::fdt ALIAS movetrics_fdt)
target_include_directories(movetrics_fdt PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:include>)
target_compile_features(movetrics_fdt PUBLIC cxx_std_17)
set_target_properties(movetrics_fdt PROPERTIES CXX_EXTENSIONS OFF)
movetrics_fdt_warnings(movetrics_fdt)
if(WIN32)
    # Winsock for the TCP link; Windows 7 or later.
    target_link_libraries(movetrics_fdt PRIVATE ws2_32)
    target_compile_definitions(movetrics_fdt PRIVATE _WIN32_WINNT=0x0601)
endif()

if(MOVETRICS_FDT_BUILD_EXAMPLES)
    add_executable(fdt_sample_client examples/sample_client.cpp)
    target_link_libraries(fdt_sample_client PRIVATE movetrics_fdt)
    movetrics_fdt_warnings(fdt_sample_client)
endif()

if(MOVETRICS_FDT_BUILD_TESTS)
    enable_testing()
    foreach(name vectors client adapter)
        add_executable(fdt_test_${name} tests/test_${name}.cpp)
        target_link_libraries(fdt_test_${name} PRIVATE movetrics_fdt)
        target_include_directories(fdt_test_${name} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/examples)
        movetrics_fdt_warnings(fdt_test_${name})
    endforeach()
    add_test(NAME vectors COMMAND fdt_test_vectors "${MOVETRICS_FDT_VECTORS}")
    add_test(NAME client COMMAND fdt_test_client)
    add_test(NAME adapter COMMAND fdt_test_adapter)

    # End to end: the C++ client against the SDK's simulator over TCP, as a Windows engineer runs it without an FDT.
    find_package(Python3 3.10 COMPONENTS Interpreter)
    if(Python3_FOUND AND EXISTS "${MOVETRICS_FDT_PYTHON_DIR}/movetrics_fdt/simulator.py")
        add_executable(fdt_test_e2e tests/e2e_simulator.cpp)
        target_link_libraries(fdt_test_e2e PRIVATE movetrics_fdt)
        movetrics_fdt_warnings(fdt_test_e2e)
        set(e2e_args --e2e $<TARGET_FILE:fdt_test_e2e> --python-dir "${MOVETRICS_FDT_PYTHON_DIR}")
        if(MOVETRICS_FDT_BUILD_EXAMPLES)
            list(APPEND e2e_args --sample $<TARGET_FILE:fdt_sample_client>)
        endif()
        add_test(NAME e2e_simulator
                 COMMAND ${Python3_EXECUTABLE} -I "${CMAKE_CURRENT_SOURCE_DIR}/tests/run_e2e.py" ${e2e_args})
        set_tests_properties(e2e_simulator PROPERTIES TIMEOUT 300)
    else()
        message(STATUS "movetrics_fdt: no Python 3.10+ found, so the end-to-end test against the simulator is off")
    endif()
endif()
