// A small JSON reader for the tests: enough for the SDK's vector files (objects, arrays, strings, numbers, true,
// false, null). Numbers keep their text, so 64-bit integers are read exactly. Not a general-purpose parser.
//
// Apache-2.0. Copyright 2026 Movetrics.

#ifndef MOVETRICS_FDT_TESTS_JSON_HPP
#define MOVETRICS_FDT_TESTS_JSON_HPP

#include <cctype>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <map>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace testjson {

struct Value {
    enum class Kind { Null, Bool, Number, String, Array, Object };
    Kind kind = Kind::Null;
    bool boolean = false;
    std::string text;  // the string, or the number as written
    std::vector<Value> items;
    std::vector<std::pair<std::string, Value>> members;  // in file order

    bool is_null() const { return kind == Kind::Null; }
    bool has(const std::string& key) const {
        for (const auto& member : members) {
            if (member.first == key) return true;
        }
        return false;
    }
    const Value& operator[](const std::string& key) const {
        for (const auto& member : members) {
            if (member.first == key) return member.second;
        }
        throw std::runtime_error("JSON object has no member '" + key + "'");
    }
    const Value& operator[](std::size_t index) const { return items.at(index); }
    std::size_t size() const { return kind == Kind::Array ? items.size() : members.size(); }
    const std::string& str() const {
        if (kind != Kind::String) throw std::runtime_error("JSON value is not a string");
        return text;
    }
    double num() const {
        if (kind != Kind::Number) throw std::runtime_error("JSON value is not a number");
        return std::strtod(text.c_str(), nullptr);
    }
    long long i64() const {
        if (kind != Kind::Number) throw std::runtime_error("JSON value is not a number");
        return std::strtoll(text.c_str(), nullptr, 10);
    }
    unsigned long long u64() const {
        if (kind != Kind::Number) throw std::runtime_error("JSON value is not a number");
        return std::strtoull(text.c_str(), nullptr, 10);
    }
    bool is_integer() const {
        return kind == Kind::Number && text.find_first_of(".eE") == std::string::npos;
    }
};

class Parser {
public:
    explicit Parser(const std::string& source) : s_(source) {}

    Value parse() {
        Value value = parse_value();
        skip_space();
        if (at_ != s_.size()) fail("text after the JSON value");
        return value;
    }

private:
    [[noreturn]] void fail(const std::string& what) const {
        throw std::runtime_error("JSON: " + what + " at offset " + std::to_string(at_));
    }
    void skip_space() {
        while (at_ < s_.size() && (s_[at_] == ' ' || s_[at_] == '\n' || s_[at_] == '\r' || s_[at_] == '\t')) ++at_;
    }
    bool take(const char* word) {
        const std::string w(word);
        if (s_.compare(at_, w.size(), w) == 0) {
            at_ += w.size();
            return true;
        }
        return false;
    }
    Value parse_value() {
        skip_space();
        if (at_ >= s_.size()) fail("unexpected end");
        Value value;
        const char c = s_[at_];
        if (c == '{') {
            value.kind = Value::Kind::Object;
            ++at_;
            skip_space();
            if (at_ < s_.size() && s_[at_] == '}') {
                ++at_;
                return value;
            }
            for (;;) {
                skip_space();
                std::string key = parse_string();
                skip_space();
                if (at_ >= s_.size() || s_[at_] != ':') fail("expected ':'");
                ++at_;
                value.members.emplace_back(std::move(key), parse_value());
                skip_space();
                if (at_ < s_.size() && s_[at_] == ',') {
                    ++at_;
                    continue;
                }
                if (at_ < s_.size() && s_[at_] == '}') {
                    ++at_;
                    return value;
                }
                fail("expected ',' or '}'");
            }
        }
        if (c == '[') {
            value.kind = Value::Kind::Array;
            ++at_;
            skip_space();
            if (at_ < s_.size() && s_[at_] == ']') {
                ++at_;
                return value;
            }
            for (;;) {
                value.items.push_back(parse_value());
                skip_space();
                if (at_ < s_.size() && s_[at_] == ',') {
                    ++at_;
                    continue;
                }
                if (at_ < s_.size() && s_[at_] == ']') {
                    ++at_;
                    return value;
                }
                fail("expected ',' or ']'");
            }
        }
        if (c == '"') {
            value.kind = Value::Kind::String;
            value.text = parse_string();
            return value;
        }
        if (take("true")) {
            value.kind = Value::Kind::Bool;
            value.boolean = true;
            return value;
        }
        if (take("false")) {
            value.kind = Value::Kind::Bool;
            return value;
        }
        if (take("null")) return value;
        if (c == '-' || (c >= '0' && c <= '9')) {
            const std::size_t begin = at_;
            ++at_;
            while (at_ < s_.size() && (std::isdigit(static_cast<unsigned char>(s_[at_])) || s_[at_] == '.' ||
                                       s_[at_] == 'e' || s_[at_] == 'E' || s_[at_] == '+' || s_[at_] == '-')) {
                ++at_;
            }
            value.kind = Value::Kind::Number;
            value.text = s_.substr(begin, at_ - begin);
            return value;
        }
        fail("unexpected character");
    }
    static void put_utf8(std::string& out, unsigned code) {
        if (code < 0x80) {
            out.push_back(static_cast<char>(code));
        } else if (code < 0x800) {
            out.push_back(static_cast<char>(0xC0 | (code >> 6)));
            out.push_back(static_cast<char>(0x80 | (code & 0x3F)));
        } else if (code < 0x10000) {
            out.push_back(static_cast<char>(0xE0 | (code >> 12)));
            out.push_back(static_cast<char>(0x80 | ((code >> 6) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | (code & 0x3F)));
        } else {
            out.push_back(static_cast<char>(0xF0 | (code >> 18)));
            out.push_back(static_cast<char>(0x80 | ((code >> 12) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | ((code >> 6) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | (code & 0x3F)));
        }
    }
    unsigned hex4() {
        if (at_ + 4 > s_.size()) fail("short \\u escape");
        const unsigned value = static_cast<unsigned>(std::stoul(s_.substr(at_, 4), nullptr, 16));
        at_ += 4;
        return value;
    }
    std::string parse_string() {
        if (at_ >= s_.size() || s_[at_] != '"') fail("expected a string");
        ++at_;
        std::string out;
        while (at_ < s_.size() && s_[at_] != '"') {
            char c = s_[at_++];
            if (c != '\\') {
                out.push_back(c);
                continue;
            }
            if (at_ >= s_.size()) fail("unfinished escape");
            c = s_[at_++];
            switch (c) {
                case '"': out.push_back('"'); break;
                case '\\': out.push_back('\\'); break;
                case '/': out.push_back('/'); break;
                case 'b': out.push_back('\b'); break;
                case 'f': out.push_back('\f'); break;
                case 'n': out.push_back('\n'); break;
                case 'r': out.push_back('\r'); break;
                case 't': out.push_back('\t'); break;
                case 'u': {
                    unsigned code = hex4();
                    if (code >= 0xD800 && code < 0xDC00 && at_ + 6 <= s_.size() && s_[at_] == '\\' &&
                        s_[at_ + 1] == 'u') {
                        at_ += 2;
                        const unsigned low = hex4();
                        code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00);
                    }
                    put_utf8(out, code);
                    break;
                }
                default: fail("unknown escape");
            }
        }
        if (at_ >= s_.size()) fail("unfinished string");
        ++at_;
        return out;
    }

    const std::string& s_;
    std::size_t at_ = 0;
};

inline Value parse(const std::string& text) { return Parser(text).parse(); }

inline Value load(const std::string& path) {
    std::ifstream file(path, std::ios::binary);
    if (!file) throw std::runtime_error("cannot open " + path);
    std::ostringstream content;
    content << file.rdbuf();
    return parse(content.str());
}

}  // namespace testjson

#endif  // MOVETRICS_FDT_TESTS_JSON_HPP
