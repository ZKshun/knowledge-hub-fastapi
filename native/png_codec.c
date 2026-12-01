/* Project MIT wrapper around the unmodified vendored Chromium zlib. */
#include <limits.h>
#include <stddef.h>
#include <string.h>
#include "zlib.h"

#define KH_EXPORT __attribute__((visibility("default")))

KH_EXPORT size_t kh_png_deflate_bound(size_t input_size, int window_bits) {
    if (input_size > UINT_MAX || window_bits < 8 || window_bits > 15) return 0;
    z_stream stream;
    memset(&stream, 0, sizeof(stream));
    if (deflateInit2(&stream, 6, Z_DEFLATED, window_bits, 8, Z_FILTERED) != Z_OK)
        return 0;
    size_t bound = (size_t)deflateBound(&stream, (uLong)input_size);
    deflateEnd(&stream);
    return bound;
}

KH_EXPORT int kh_png_deflate(const unsigned char *input, size_t input_size,
                            unsigned char *output, size_t capacity, int window_bits,
                            size_t *output_size) {
    if (!input || !output || !output_size || input_size > UINT_MAX ||
        capacity > UINT_MAX || window_bits < 8 || window_bits > 15)
        return Z_STREAM_ERROR;
    *output_size = 0;
    z_stream stream;
    memset(&stream, 0, sizeof(stream));
    int status = deflateInit2(&stream, 6, Z_DEFLATED, window_bits, 8, Z_FILTERED);
    if (status != Z_OK) return status;
    stream.next_in = (Bytef *)input;
    stream.avail_in = (uInt)input_size;
    stream.next_out = output;
    stream.avail_out = (uInt)capacity;
    /* libpng retains state during NO_FLUSH input and finishes after the last row. */
    if (input_size) status = deflate(&stream, Z_NO_FLUSH);
    if (status == Z_OK) status = deflate(&stream, Z_FINISH);
    *output_size = stream.total_out;
    int ended = deflateEnd(&stream);
    return status == Z_STREAM_END ? ended : status;
}

KH_EXPORT const char *kh_zlib_version(void) { return zlibVersion(); }
