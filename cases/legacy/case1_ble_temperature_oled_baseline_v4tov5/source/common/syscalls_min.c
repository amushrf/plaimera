/*
 * syscalls_min.c - newlib system-call stubs for a bare-metal image without a
 * console or file system. crt0 pulls in exit(), which references these;
 * without them the linker warns that the nosys versions "always fail".
 * Nothing in the application calls stdio.
 */
#include <errno.h>
#include <stdint.h>
#include <sys/stat.h>

int _close(int fd);
int _lseek(int fd, int offset, int whence);
int _read(int fd, char *buf, int len);
int _write(int fd, const char *buf, int len);
int _fstat(int fd, struct stat *st);
int _isatty(int fd);

int _close(int fd)
{
  (void)fd;
  errno = EBADF;
  return -1;
}

int _lseek(int fd, int offset, int whence)
{
  (void)fd;
  (void)offset;
  (void)whence;
  return 0;
}

int _read(int fd, char *buf, int len)
{
  (void)fd;
  (void)buf;
  (void)len;
  return 0;
}

int _write(int fd, const char *buf, int len)
{
  (void)fd;
  (void)buf;
  return len;   /* discard */
}

int _fstat(int fd, struct stat *st)
{
  (void)fd;
  st->st_mode = S_IFCHR;
  return 0;
}

int _isatty(int fd)
{
  (void)fd;
  return 1;
}
