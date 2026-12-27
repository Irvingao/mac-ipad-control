// Local in-memory measurements of the iPad USB image. No desktop capture, files or network.
#include <CoreGraphics/CoreGraphics.h>
#include <ImageIO/ImageIO.h>
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned char Byte;
static inline int channel_delta(const Byte *a, const Byte *b) {
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2]);
}
int unpack_image(const Byte *data, int bytes, Byte *rgb, int w, int h, int scale) {
    if (!data || !rgb || bytes <= 0 || w < 1 || h < 1 || scale < 1 || w > 4096 || h > 4096 ||
        w < scale || h < scale)
        return 0;
    CFDataRef input = CFDataCreateWithBytesNoCopy(NULL, data, bytes, kCFAllocatorNull);
    if (!input)
        return 0;
    CGImageSourceRef src = CGImageSourceCreateWithData(input, NULL);
    CGImageRef img = src ? CGImageSourceCreateImageAtIndex(src, 0, NULL) : NULL;
    if (src)
        CFRelease(src);
    int a = w / scale, b = h / scale, ok = 0;
    if (img && CGImageGetWidth(img) == (size_t)w && CGImageGetHeight(img) == (size_t)h) {
        CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
        if (!cs) {
            CGImageRelease(img);
            CFRelease(input);
            return 0;
        }
        CGContextRef ctx = CGBitmapContextCreate(
            rgb, a, b, 8, a * 4, cs, kCGBitmapByteOrder32Big | kCGImageAlphaNoneSkipLast);
        if (ctx) {
            CGContextSetInterpolationQuality(ctx, kCGInterpolationMedium);
            CGContextDrawImage(ctx, CGRectMake(0, 0, a, b), img);
            CGContextRelease(ctx);
            ok = 1;
        }
        CGColorSpaceRelease(cs);
    }
    if (img)
        CGImageRelease(img);
    CFRelease(input);
    return ok;
}
// Difference regions. If c is present, detect only changes common to both comparisons.
typedef struct {
    int n, x0, y0, x1, y1;
    int64_t light;
    int inside, ring;
} Box;
int changes(const Byte *a, const Byte *b, const Byte *c, int w, int h, int threshold, Box *out,
            int count) {
    if (w <= 0 || h <= 0 || w > 4096 || h > 4096 || !a || !b || !out || count < 1 ||
        threshold < 1 || threshold > 255)
        return -1;
    int total = w * h, found = 0;
    Byte *mask = calloc(total, 1);
    int *queue = malloc(total * sizeof(int));
    if (!mask || !queue) {
        free(mask);
        free(queue);
        return -1;
    }
    for (int i = 0; i < total; i++) {
        int k = 4 * i;
        mask[i] = channel_delta(a + k, b + k) >= threshold * 3 &&
                  (!c || channel_delta(c + k, b + k) >= threshold * 3);
    }
    for (int s = 0; s < total; s++) {
        if (mask[s] != 1)
            continue;
        int x = s % w, y = s / w;
        Box v = {1, x, y, x, y, 0, 0, 0};
        queue[0] = s;
        mask[s] = 2;
        for (int i = 0; i < v.n; i++) {
            int p = queue[i];
            x = p % w;
            y = p / w;
            if (x < v.x0)
                v.x0 = x;
            if (x > v.x1)
                v.x1 = x;
            if (y < v.y0)
                v.y0 = y;
            if (y > v.y1)
                v.y1 = y;
            const Byte *p1 = a + p * 4, *p2 = b + p * 4;
            v.light += p2[0] + p2[1] + p2[2] - p1[0] - p1[1] - p1[2];
            for (int j = (y == 0 ? 0 : y - 1); j <= y + 1 && j < h; j++) {
                for (int k = (x == 0 ? 0 : x - 1); k <= x + 1 && k < w; k++) {
                    int p3 = j * w + k;
                    if (mask[p3] == 1) {
                        mask[p3] = 2;
                        queue[v.n++] = p3;
                    }
                }
            }
        }
        if (v.n < 5)
            continue;
        double cx = (v.x0 + v.x1) * 0.5, cy = (v.y0 + v.y1) * 0.5;
        double rx = (v.x1 - v.x0 + 1) * 0.5, ry = (v.y1 - v.y0 + 1) * 0.5;
        for (int i = 0; i < v.n; i++) {
            double u = (queue[i] % w - cx) / rx, t = (queue[i] / w - cy) / ry;
            if (u * u + t * t <= 1.06)
                v.inside++;
            else
                v.ring++;
        }
        int k = found;
        if (found < count)
            found++;
        while (k > 0 && out[k - 1].n < v.n) {
            if (k < count)
                out[k] = out[k - 1];
            k--;
        }
        if (k < count)
            out[k] = v;
    }
    free(mask);
    free(queue);
    return found;
}
double fraction_changed(const Byte *a, const Byte *b, int w, int h, int x0, int y0, int x1, int y1,
                        int limit) {
    if (w <= 0 || h <= 0 || w > 4096 || h > 4096 || limit < 0 || limit > 255 || !a || !b ||
        x0 < 0 || y0 < 0 || x1 > w || y1 > h || x1 <= x0 || y1 <= y0)
        return 1.0;
    int changed = 0;
    for (int y = y0; y < y1; y++)
        for (int x = x0; x < x1; x++) {
            int i = 4 * (y * w + x);
            changed += channel_delta(a + i, b + i) > limit * 3;
        }
    return changed / ((double)(x1 - x0) * (y1 - y0));
}

// Use the system's on-device Mandarin transform, without shell arguments, cloud requests or a
// cache.
int mandarin(const char *utf8, char *output, int capacity) {
    if (!utf8 || !output || capacity < 1 || capacity > 4096 || strlen(utf8) > 256)
        return 0;
    CFMutableStringRef value = CFStringCreateMutable(NULL, 0);
    if (!value)
        return 0;
    CFStringAppendCString(value, utf8, kCFStringEncodingUTF8);
    int ok = CFStringTransform(value, NULL, kCFStringTransformMandarinLatin, false) &&
             CFStringGetCString(value, output, capacity, kCFStringEncodingUTF8);
    CFRelease(value);
    return ok;
}
