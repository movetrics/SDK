// The links to the FDT: USB serial (Win32 COM ports, POSIX termios) and TCP (Winsock 2, BSD sockets).
//
// Apache-2.0. Copyright 2026 Movetrics.

#if defined(_WIN32)
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#else
#include <arpa/inet.h>
#include <cerrno>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <termios.h>
#include <unistd.h>
#if defined(__APPLE__)
#include <IOKit/serial/ioss.h>
#endif
#endif

#include "movetrics/fdt_client.hpp"

#include <algorithm>
#include <cstring>
#include <string>

namespace movetrics {
namespace fdt {

namespace {

#if defined(_WIN32)

std::string last_error_text(DWORD code = GetLastError()) {
    char* text = nullptr;
    const DWORD size = FormatMessageA(FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM |
                                          FORMAT_MESSAGE_IGNORE_INSERTS,
                                      nullptr, code, 0, reinterpret_cast<LPSTR>(&text), 0, nullptr);
    std::string out = size && text ? std::string(text, size) : "error " + std::to_string(code);
    if (text) LocalFree(text);
    while (!out.empty() && (out.back() == '\n' || out.back() == '\r' || out.back() == ' ')) out.pop_back();
    return out + " (" + std::to_string(code) + ")";
}

class Win32Serial final : public Transport {
public:
    Win32Serial(const std::string& port, unsigned baud) : port_(port) {
        // "\\.\COM12": the device namespace works for every port number; plain "COM12" fails above COM9.
        const std::string path = port.rfind("\\\\.\\", 0) == 0 ? port : "\\\\.\\" + port;
        handle_ = CreateFileA(path.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr, OPEN_EXISTING, 0, nullptr);
        if (handle_ == INVALID_HANDLE_VALUE) throw TransportError("cannot open " + port + ": " + last_error_text());
        // 64 KiB in: 0.4 s of a 150 kB/s stream, so a short pause in the reading thread loses nothing.
        SetupComm(handle_, 1 << 16, 1 << 12);
        DCB dcb{};
        dcb.DCBlength = sizeof(dcb);
        if (!GetCommState(handle_, &dcb)) fail("GetCommState");
        dcb.BaudRate = baud;
        dcb.ByteSize = 8;
        dcb.Parity = NOPARITY;
        dcb.StopBits = ONESTOPBIT;
        dcb.fBinary = TRUE;
        dcb.fParity = FALSE;
        dcb.fOutxCtsFlow = FALSE;
        dcb.fOutxDsrFlow = FALSE;
        // DTR and RTS stay low, as the Python client and the Android app keep them.
        dcb.fDtrControl = DTR_CONTROL_DISABLE;
        dcb.fRtsControl = RTS_CONTROL_DISABLE;
        dcb.fDsrSensitivity = FALSE;
        dcb.fOutX = FALSE;
        dcb.fInX = FALSE;
        dcb.fErrorChar = FALSE;
        dcb.fNull = FALSE;
        dcb.fAbortOnError = FALSE;
        if (!SetCommState(handle_, &dcb)) fail("SetCommState (" + std::to_string(baud) + " baud)");
        PurgeComm(handle_, PURGE_RXCLEAR | PURGE_TXCLEAR);
    }
    ~Win32Serial() override { close(); }

    void write(const std::uint8_t* data, std::size_t size) override {
        require_open();
        set_timeouts(0);
        std::size_t sent = 0;
        while (sent < size) {
            DWORD done = 0;
            if (!WriteFile(handle_, data + sent, static_cast<DWORD>(size - sent), &done, nullptr)) fail("write");
            if (done == 0) throw TransportError("write to " + port_ + " timed out");
            sent += done;
        }
    }

    std::size_t read(std::uint8_t* buffer, std::size_t capacity, int timeout_ms) override {
        require_open();
        set_timeouts(timeout_ms);
        DWORD got = 0;
        if (!ReadFile(handle_, buffer, static_cast<DWORD>(capacity), &got, nullptr)) {
            DWORD errors = 0;
            ClearCommError(handle_, &errors, nullptr);
            fail("read");
        }
        return got;
    }

    void close() noexcept override {
        if (handle_ != INVALID_HANDLE_VALUE) {
            CloseHandle(handle_);
            handle_ = INVALID_HANDLE_VALUE;
        }
    }

    std::string name() const override { return port_; }

private:
    void require_open() const {
        if (handle_ == INVALID_HANDLE_VALUE) throw TransportError(port_ + " is closed");
    }
    [[noreturn]] void fail(const std::string& what) const {
        throw TransportError(what + " on " + port_ + " failed: " + last_error_text());
    }
    void set_timeouts(int read_timeout_ms) {
        if (read_timeout_ms == current_timeout_ms_) return;
        COMMTIMEOUTS timeouts{};
        if (read_timeout_ms <= 0) {
            // Return at once with whatever is in the driver's buffer.
            timeouts.ReadIntervalTimeout = MAXDWORD;
        } else {
            // Return as soon as any byte is there, or after read_timeout_ms with none (documented in COMMTIMEOUTS).
            timeouts.ReadIntervalTimeout = MAXDWORD;
            timeouts.ReadTotalTimeoutMultiplier = MAXDWORD;
            timeouts.ReadTotalTimeoutConstant = static_cast<DWORD>(read_timeout_ms);
        }
        timeouts.WriteTotalTimeoutConstant = 2000;
        if (!SetCommTimeouts(handle_, &timeouts)) fail("SetCommTimeouts");
        current_timeout_ms_ = read_timeout_ms;
    }

    std::string port_;
    HANDLE handle_ = INVALID_HANDLE_VALUE;
    int current_timeout_ms_ = -2;
};

// Winsock is started once for the life of the program.
void start_winsock() {
    static const bool started = [] {
        WSADATA data;
        const int code = WSAStartup(MAKEWORD(2, 2), &data);
        if (code != 0) throw TransportError("WSAStartup failed: " + last_error_text(static_cast<DWORD>(code)));
        return true;
    }();
    (void)started;
}

using Socket = SOCKET;
using IoLength = int;       // send() and recv() take int on Windows
using AddressLength = int;  // and connect() an int address length
constexpr Socket kNoSocket = INVALID_SOCKET;
constexpr int kSendFlags = 0;
// getaddrinfo returns a Winsock error code on Windows.
std::string resolve_error_text(int code) { return last_error_text(static_cast<DWORD>(code)); }
void no_sigpipe(Socket) {}
int socket_error() { return WSAGetLastError(); }
std::string socket_error_text(int code) { return last_error_text(static_cast<DWORD>(code)); }
bool would_block(int code) { return code == WSAEWOULDBLOCK || code == WSAEINPROGRESS || code == WSAEINTR; }
void close_socket(Socket s) { closesocket(s); }
void set_nonblocking(Socket s) {
    u_long on = 1;
    ioctlsocket(s, FIONBIO, &on);
}

// Waits until s can be read (or written); true when ready, false on timeout.
bool wait_socket(Socket s, bool for_write, int timeout_ms) {
    fd_set set;
    FD_ZERO(&set);
    FD_SET(s, &set);
    fd_set errors;
    FD_ZERO(&errors);
    FD_SET(s, &errors);
    timeval tv{timeout_ms / 1000, (timeout_ms % 1000) * 1000};
    const int r = select(0, for_write ? nullptr : &set, for_write ? &set : nullptr, &errors,
                         timeout_ms < 0 ? nullptr : &tv);
    if (r == SOCKET_ERROR) throw TransportError("select failed: " + socket_error_text(socket_error()));
    return r > 0;
}

#else  // POSIX

std::string errno_text(int code = errno) { return std::string(std::strerror(code)) + " (" + std::to_string(code) + ")"; }

class PosixSerial final : public Transport {
public:
    PosixSerial(const std::string& port, unsigned baud) : port_(port) {
        fd_ = ::open(port.c_str(), O_RDWR | O_NOCTTY | O_NONBLOCK);
        if (fd_ < 0) throw TransportError("cannot open " + port + ": " + errno_text());
        ::ioctl(fd_, TIOCEXCL);  // one commanding host at a time: a second open of the port fails
        termios tio{};
        if (::tcgetattr(fd_, &tio) != 0) fail("tcgetattr");
        ::cfmakeraw(&tio);
        tio.c_cflag |= (CLOCAL | CREAD);
        tio.c_cflag &= ~static_cast<tcflag_t>(CSTOPB | PARENB | CSIZE);
        tio.c_cflag |= CS8;
#ifdef CRTSCTS
        tio.c_cflag &= ~static_cast<tcflag_t>(CRTSCTS);
#endif
        tio.c_iflag &= ~static_cast<tcflag_t>(IXON | IXOFF | IXANY);
        tio.c_cc[VMIN] = 0;
        tio.c_cc[VTIME] = 0;
#if defined(__APPLE__)
        // macOS has no B1500000: set a standard rate, then the real one with IOSSIOSPEED (FTDI's driver takes it).
        ::cfsetspeed(&tio, B115200);
        if (::tcsetattr(fd_, TCSANOW, &tio) != 0) fail("tcsetattr");
        speed_t speed = static_cast<speed_t>(baud);
        if (::ioctl(fd_, IOSSIOSPEED, &speed) != 0 && !is_pseudo_terminal()) fail("IOSSIOSPEED " + std::to_string(baud));
#else
        const speed_t speed = speed_for(baud);
        ::cfsetispeed(&tio, speed);
        ::cfsetospeed(&tio, speed);
        if (::tcsetattr(fd_, TCSANOW, &tio) != 0) fail("tcsetattr (" + std::to_string(baud) + " baud)");
#endif
        // DTR and RTS low, as the Python client and the Android app keep them. A pseudo-terminal has neither line.
        int lines = TIOCM_DTR | TIOCM_RTS;
        ::ioctl(fd_, TIOCMBIC, &lines);
        ::tcflush(fd_, TCIOFLUSH);
    }
    ~PosixSerial() override { close(); }

    void write(const std::uint8_t* data, std::size_t size) override {
        require_open();
        std::size_t sent = 0;
        while (sent < size) {
            const ssize_t n = ::write(fd_, data + sent, size - sent);
            if (n > 0) {
                sent += static_cast<std::size_t>(n);
                continue;
            }
            if (n < 0 && (errno == EAGAIN || errno == EINTR)) {
                pollfd p{fd_, POLLOUT, 0};
                if (::poll(&p, 1, 2000) == 0) throw TransportError("write to " + port_ + " timed out");
                continue;
            }
            fail("write");
        }
    }

    std::size_t read(std::uint8_t* buffer, std::size_t capacity, int timeout_ms) override {
        require_open();
        pollfd p{fd_, POLLIN, 0};
        const int r = ::poll(&p, 1, timeout_ms < 0 ? -1 : timeout_ms);
        if (r < 0) {
            if (errno == EINTR) return 0;
            fail("poll");
        }
        if (r == 0) return 0;
        const ssize_t n = ::read(fd_, buffer, capacity);
        if (n > 0) return static_cast<std::size_t>(n);
        if (n < 0 && (errno == EAGAIN || errno == EINTR)) return 0;
        if (n == 0 || (p.revents & (POLLHUP | POLLERR | POLLNVAL))) throw TransportError(port_ + " was closed");
        fail("read");
    }

    void close() noexcept override {
        if (fd_ >= 0) {
            ::close(fd_);
            fd_ = -1;
        }
    }

    std::string name() const override { return port_; }

private:
    void require_open() const {
        if (fd_ < 0) throw TransportError(port_ + " is closed");
    }
    [[noreturn]] void fail(const std::string& what) const {
        throw TransportError(what + " on " + port_ + " failed: " + errno_text());
    }
    bool is_pseudo_terminal() const {
        int lines = 0;
        return ::ioctl(fd_, TIOCMGET, &lines) != 0;
    }
    static speed_t speed_for(unsigned baud) {
        switch (baud) {
            case 9600: return B9600;
            case 19200: return B19200;
            case 38400: return B38400;
            case 57600: return B57600;
            case 115200: return B115200;
            case 230400: return B230400;
#ifdef B460800
            case 460800: return B460800;
#endif
#ifdef B921600
            case 921600: return B921600;
#endif
#ifdef B1000000
            case 1000000: return B1000000;
#endif
#ifdef B1500000
            case 1500000: return B1500000;
#endif
#ifdef B2000000
            case 2000000: return B2000000;
#endif
            default:
                throw TransportError(std::to_string(baud) + " baud is not available on this system");
        }
    }

    std::string port_;
    int fd_ = -1;
};

void start_winsock() {}
using Socket = int;
using IoLength = std::size_t;
using AddressLength = socklen_t;
constexpr Socket kNoSocket = -1;
std::string resolve_error_text(int code) { return gai_strerror(code); }
// A send to a socket the other side closed must fail with an error, not end the program with SIGPIPE.
#if defined(MSG_NOSIGNAL)
constexpr int kSendFlags = MSG_NOSIGNAL;
void no_sigpipe(Socket) {}
#else
constexpr int kSendFlags = 0;
void no_sigpipe(Socket s) {
#if defined(SO_NOSIGPIPE)
    int one = 1;
    ::setsockopt(s, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one));
#else
    (void)s;
#endif
}
#endif
int socket_error() { return errno; }
std::string socket_error_text(int code) { return errno_text(code); }
bool would_block(int code) { return code == EWOULDBLOCK || code == EAGAIN || code == EINPROGRESS || code == EINTR; }
void close_socket(Socket s) { ::close(s); }
void set_nonblocking(Socket s) { ::fcntl(s, F_SETFL, ::fcntl(s, F_GETFL, 0) | O_NONBLOCK); }

bool wait_socket(Socket s, bool for_write, int timeout_ms) {
    pollfd p{s, static_cast<short>(for_write ? POLLOUT : POLLIN), 0};
    const int r = ::poll(&p, 1, timeout_ms < 0 ? -1 : timeout_ms);
    if (r < 0) {
        if (errno == EINTR) return false;
        throw TransportError("poll failed: " + errno_text());
    }
    return r > 0;
}

#endif

class TcpLink final : public Transport {
public:
    TcpLink(const std::string& host, unsigned short port, int connect_timeout_ms)
        : name_("tcp:" + host + ":" + std::to_string(port)) {
        start_winsock();
        addrinfo hints{};
        hints.ai_family = AF_UNSPEC;
        hints.ai_socktype = SOCK_STREAM;
        hints.ai_protocol = IPPROTO_TCP;
        addrinfo* found = nullptr;
        const std::string service = std::to_string(port);
        const int code = getaddrinfo(host.c_str(), service.c_str(), &hints, &found);
        if (code != 0 || !found) throw TransportError("cannot resolve " + host + ": " + resolve_error_text(code));
        std::string why = "no address";
        for (addrinfo* at = found; at && socket_ == kNoSocket; at = at->ai_next) {
            Socket s = ::socket(at->ai_family, at->ai_socktype, at->ai_protocol);
            if (s == kNoSocket) continue;
            no_sigpipe(s);
            set_nonblocking(s);
            int ok = ::connect(s, at->ai_addr, static_cast<AddressLength>(at->ai_addrlen));
            if (ok != 0 && would_block(socket_error())) {
                if (wait_socket(s, true, connect_timeout_ms)) {
                    int error = 0;
                    socklen_t length = sizeof(error);
                    getsockopt(s, SOL_SOCKET, SO_ERROR, reinterpret_cast<char*>(&error), &length);
                    ok = error == 0 ? 0 : -1;
                    if (error) why = socket_error_text(error);
                } else {
                    why = "no answer within " + std::to_string(connect_timeout_ms) + " ms";
                }
            } else if (ok != 0) {
                why = socket_error_text(socket_error());
            }
            if (ok == 0) {
                socket_ = s;
            } else {
                close_socket(s);
            }
        }
        freeaddrinfo(found);
        if (socket_ == kNoSocket) throw TransportError("cannot connect to " + name_ + ": " + why);
        // Commands are a few bytes each: send them at once instead of waiting to fill a packet.
        int one = 1;
        setsockopt(socket_, IPPROTO_TCP, TCP_NODELAY, reinterpret_cast<const char*>(&one), sizeof(one));
    }
    ~TcpLink() override { close(); }

    void write(const std::uint8_t* data, std::size_t size) override {
        require_open();
        std::size_t sent = 0;
        while (sent < size) {
            const std::size_t chunk = std::min<std::size_t>(size - sent, 1 << 20);
            const auto n = ::send(socket_, reinterpret_cast<const char*>(data + sent), static_cast<IoLength>(chunk),
                                  kSendFlags);
            if (n > 0) {
                sent += static_cast<std::size_t>(n);
                continue;
            }
            const int error = socket_error();
            if (n < 0 && would_block(error)) {
                if (!wait_socket(socket_, true, 2000)) throw TransportError("write to " + name_ + " timed out");
                continue;
            }
            throw TransportError("write to " + name_ + " failed: " + socket_error_text(error));
        }
    }

    std::size_t read(std::uint8_t* buffer, std::size_t capacity, int timeout_ms) override {
        require_open();
        if (!wait_socket(socket_, false, timeout_ms)) return 0;
        const std::size_t want = std::min<std::size_t>(capacity, 1 << 20);
        const auto n = ::recv(socket_, reinterpret_cast<char*>(buffer), static_cast<IoLength>(want), 0);
        if (n > 0) return static_cast<std::size_t>(n);
        if (n == 0) throw TransportError(name_ + " was closed by the other side");
        const int error = socket_error();
        if (would_block(error)) return 0;
        throw TransportError("read from " + name_ + " failed: " + socket_error_text(error));
    }

    void close() noexcept override {
        if (socket_ != kNoSocket) {
            close_socket(socket_);
            socket_ = kNoSocket;
        }
    }

    std::string name() const override { return name_; }

private:
    void require_open() const {
        if (socket_ == kNoSocket) throw TransportError(name_ + " is closed");
    }

    std::string name_;
    Socket socket_ = kNoSocket;
};

}  // namespace

std::unique_ptr<Transport> open_serial(const std::string& port, unsigned baud) {
    if (port.empty()) throw TransportError("name a serial port, for example COM3 or /dev/ttyUSB0");
#if defined(_WIN32)
    return std::make_unique<Win32Serial>(port, baud);
#else
    return std::make_unique<PosixSerial>(port, baud);
#endif
}

std::unique_ptr<Transport> open_tcp(const std::string& host, unsigned short port, int connect_timeout_ms) {
    return std::make_unique<TcpLink>(host, port, connect_timeout_ms);
}

std::unique_ptr<Transport> open_link(const std::string& where) {
    if (where.rfind("tcp:", 0) == 0) {
        const std::string rest = where.substr(4);
        const std::size_t colon = rest.rfind(':');
        if (colon == std::string::npos || colon == 0 || colon + 1 == rest.size()) {
            throw TransportError("write a TCP link as tcp:HOST:PORT, for example tcp:127.0.0.1:7800");
        }
        unsigned long port = 0;
        try {
            port = std::stoul(rest.substr(colon + 1));
        } catch (const std::exception&) {
            port = 0;
        }
        if (port == 0 || port > 65535) throw TransportError("not a TCP port: " + rest.substr(colon + 1));
        std::string host = rest.substr(0, colon);
        if (host.size() > 2 && host.front() == '[' && host.back() == ']') host = host.substr(1, host.size() - 2);
        return open_tcp(host, static_cast<unsigned short>(port));
    }
    return open_serial(where);
}

}  // namespace fdt
}  // namespace movetrics
