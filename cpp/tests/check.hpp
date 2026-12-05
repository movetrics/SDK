// The tests' checks: no framework, so the tests build wherever the library builds. A failed check prints where and
// what, and the test program ends with exit code 1.
//
// Apache-2.0. Copyright 2026 Movetrics.

#ifndef MOVETRICS_FDT_TESTS_CHECK_HPP
#define MOVETRICS_FDT_TESTS_CHECK_HPP

#include <cmath>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>

namespace check {

struct Counts {
    long checks = 0;
    long failures = 0;
    std::string scope;  // the case being checked, printed with a failure
};

inline Counts& counts() {
    static Counts c;
    return c;
}

inline void report(bool ok, const char* file, int line, const std::string& what) {
    Counts& c = counts();
    ++c.checks;
    if (ok) return;
    ++c.failures;
    std::fprintf(stderr, "FAIL %s:%d%s%s: %s\n", file, line, c.scope.empty() ? "" : " in ", c.scope.c_str(),
                 what.c_str());
}

template <class A, class B>
std::string describe(const A& a, const B& b) {
    std::ostringstream out;
    out << "got " << a << ", expected " << b;
    return out.str();
}

inline bool near(double a, double b, double tolerance) {
    if (std::isnan(a) || std::isnan(b)) return std::isnan(a) && std::isnan(b);
    return std::fabs(a - b) <= tolerance;
}

// Prints the summary and returns the exit code for main().
inline int finish(const char* name) {
    const Counts& c = counts();
    std::printf("%s: %ld checks, %ld failed\n", name, c.checks, c.failures);
    return c.failures == 0 && c.checks > 0 ? 0 : 1;
}

}  // namespace check

#define CHECK(condition) ::check::report(static_cast<bool>(condition), __FILE__, __LINE__, #condition)
#define FAIL(message) ::check::report(false, __FILE__, __LINE__, (message))
#define CHECK_EQ(actual, expected)                                                                              \
    do {                                                                                                        \
        const auto& check_a_ = (actual);                                                                        \
        const auto& check_b_ = (expected);                                                                      \
        ::check::report(check_a_ == check_b_, __FILE__, __LINE__,                                               \
                        std::string(#actual " == " #expected ": ") + ::check::describe(check_a_, check_b_));    \
    } while (0)
#define CHECK_NEAR(actual, expected, tolerance)                                                                 \
    do {                                                                                                        \
        const double check_a_ = (actual);                                                                       \
        const double check_b_ = (expected);                                                                     \
        ::check::report(::check::near(check_a_, check_b_, (tolerance)), __FILE__, __LINE__,                     \
                        std::string(#actual " ~ " #expected ": ") + ::check::describe(check_a_, check_b_));     \
    } while (0)
// Checks that the statement throws the exception type (or a type derived from it).
#define CHECK_THROWS(type, statement)                                                                           \
    do {                                                                                                        \
        bool check_thrown_ = false;                                                                             \
        try {                                                                                                   \
            statement;                                                                                          \
        } catch (const type&) {                                                                                 \
            check_thrown_ = true;                                                                               \
        } catch (const std::exception& check_other_) {                                                          \
            ::check::report(false, __FILE__, __LINE__,                                                          \
                            std::string(#statement " threw another exception: ") + check_other_.what());        \
            check_thrown_ = true;                                                                               \
            break;                                                                                              \
        }                                                                                                       \
        ::check::report(check_thrown_, __FILE__, __LINE__, #statement " throws " #type);                      \
    } while (0)

#endif  // MOVETRICS_FDT_TESTS_CHECK_HPP
