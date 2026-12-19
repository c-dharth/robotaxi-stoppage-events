/*
 * csvscan: fast single-pass redaction scan of one CSV file.
 *
 * For each column it counts non-empty cells and cells containing "redact"
 * (case-insensitive). Filler tokens such as NA, N/A, null and "Not applicable"
 * count as empty. It also reports whether the first data row is the
 * placeholder "Data set redacted" (that row is excluded from the counts).
 * Parsing follows RFC 4180: quoted fields, doubled quotes, embedded newlines.
 *
 * Output (tab-separated, one record per line):
 *   PLACEHOLDER <0|1>
 *   EXTRA <cells beyond the header width>
 *   ROWS <data rows after the header, placeholder row included>
 *   COL <index> <header> <non_empty> <redacted>
 *
 * Build: gcc -O3 -march=native -o csvscan csvscan.c
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>

#define MAXCOLS 4096
#define HDRLEN 512
#define BUFSZ (1 << 22)

static const char PAT[] = "redact";
static const char PLACE[] = "data set redacted";
/* Filler tokens that mean "no value"; they are not counted as shown data. */
static const char *FILLER[] = {"na", "n/a", "null", "none", "nan", "not applicable", 0};

static int is_filler(const char *s, int len) {
    int a = 0, b = len;
    while (a < b && isspace((unsigned char)s[a])) a++;
    while (b > a && isspace((unsigned char)s[b-1])) b--;
    if (b - a == 0 || b - a > 16) return 0;
    char t[17]; int k = 0;
    for (int i = a; i < b; i++) t[k++] = (char)tolower((unsigned char)s[i]);
    t[k] = 0;
    for (int i = 0; FILLER[i]; i++) if (strcmp(t, FILLER[i]) == 0) return 1;
    return 0;
}

static char header[MAXCOLS][HDRLEN];
static long long nonempty[MAXCOLS], redacted[MAXCOLS];
static int ncols = 0;
static long long extra = 0;

int main(int argc, char **argv) {
    if (argc != 2) { fprintf(stderr, "usage: csvscan FILE\n"); return 2; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 1; }
    unsigned char *buf = malloc(BUFSZ);

    long long row = 0;          /* 0 = header row */
    int col = 0, inq = 0, quote_pending = 0;
    int has_text = 0, kmp = 0, hit = 0;
    char cell[HDRLEN]; int clen = 0;
    int placeholder = 0, first = 1;
    size_t n;

    #define END_FIELD() do {                                              \
        cell[clen] = 0;                                                   \
        if (row == 0) {                                                   \
            if (col < MAXCOLS) {                                          \
                char *s = cell;                                           \
                if (first && (unsigned char)s[0] == 0xEF &&              \
                    (unsigned char)s[1] == 0xBB && (unsigned char)s[2] == 0xBF) s += 3; \
                first = 0;                                                \
                strncpy(header[col], s, HDRLEN - 1);                      \
                ncols = col + 1;                                          \
            }                                                             \
        } else {                                                          \
            if (row == 1 && col == 0) {                                   \
                char tmp[HDRLEN]; int k = 0, a = 0, b = clen;             \
                while (a < b && isspace((unsigned char)cell[a])) a++;     \
                while (b > a && isspace((unsigned char)cell[b-1])) b--;   \
                for (int i = a; i < b && k < HDRLEN - 1; i++)             \
                    tmp[k++] = (char)tolower((unsigned char)cell[i]);     \
                tmp[k] = 0;                                               \
                if (strcmp(tmp, PLACE) == 0) placeholder = 1;             \
            }                                                             \
            if (has_text && clen < HDRLEN - 1 && is_filler(cell, clen))  \
                has_text = 0;                                             \
            if (!(row == 1 && placeholder)) {                             \
                if (col < ncols) {                                        \
                    if (has_text) nonempty[col]++;                        \
                    if (hit) redacted[col]++;                             \
                } else if (has_text) extra++;                             \
            }                                                             \
        }                                                                 \
        col++; has_text = 0; kmp = 0; hit = 0; clen = 0;                  \
    } while (0)

    #define END_ROW() do { END_FIELD(); row++; col = 0; } while (0)

    #define PUSH(ch) do {                                                 \
        unsigned char c_ = (unsigned char)(ch);                           \
        if (c_ != ' ' && c_ != '\t') has_text = 1;                        \
        if (clen < HDRLEN - 1) cell[clen++] = (char)c_;                   \
        if (!hit) {                                                       \
            char lc = (char)tolower(c_);                                  \
            if (lc == PAT[kmp]) { kmp++; if (kmp == 6) hit = 1; }         \
            else kmp = (lc == PAT[0]) ? 1 : 0;                            \
        }                                                                 \
    } while (0)

    int pending_cr = 0, any = 0;
    while ((n = fread(buf, 1, BUFSZ, f)) > 0) {
        for (size_t i = 0; i < n; i++) {
            unsigned char c = buf[i];
            any = 1;
            if (inq) {
                if (quote_pending) {
                    quote_pending = 0;
                    if (c == '"') { PUSH('"'); continue; }
                    inq = 0;               /* closing quote; fall through */
                } else if (c == '"') { quote_pending = 1; continue; }
                else { PUSH(c); continue; }
            }
            if (pending_cr) { pending_cr = 0; if (c == '\n') continue; }
            if (c == '"') { inq = 1; }
            else if (c == ',') { END_FIELD(); }
            else if (c == '\n') { END_ROW(); }
            else if (c == '\r') { END_ROW(); pending_cr = 1; }
            else { PUSH(c); }
        }
    }
    if (quote_pending) { inq = 0; }
    /* flush a final row without a trailing newline */
    if (any && (col > 0 || clen > 0 || has_text)) END_ROW();

    printf("PLACEHOLDER\t%d\n", placeholder);
    printf("EXTRA\t%lld\n", extra);
    printf("ROWS\t%lld\n", row > 0 ? row - 1 : 0);
    for (int c = 0; c < ncols; c++) {
        for (char *q = header[c]; *q; q++)
            if (*q == '\t' || *q == '\n' || *q == '\r') *q = ' ';
        printf("COL\t%d\t%s\t%lld\t%lld\n", c, header[c], nonempty[c], redacted[c]);
    }
    free(buf); fclose(f);
    return 0;
}
