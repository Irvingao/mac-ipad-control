// Deterministic image bounds checks, suitable for AddressSanitizer and UBSan.
#include "../native/pixels.c"
#include <assert.h>
#include <stdio.h>
int main(void) {
    Byte a[64 * 64 * 4] = {0}, b[64 * 64 * 4] = {0};
    Box boxes[4];
    for (int w = 1; w <= 64; w++) {
        int h = 65 - w;
        for (int k = 0; k < w * h; k++) {
            for (int j = 0; j < 3; j++)
                b[4 * k + j] = (k % 3 == 1 || k % 11 == 0) ? 255 : 0;
        }
        int n = changes(a, b, NULL, w, h, 8, boxes, 4);
        assert(n >= 0 && n <= 4);
        for (int k = 0; k < n; k++) {
            assert(boxes[k].x0 >= 0 && boxes[k].x1 < w && boxes[k].y0 >= 0 && boxes[k].y1 < h);
            assert(boxes[k].n == boxes[k].ring + boxes[k].inside);
            assert(k == 0 || boxes[k - 1].n >= boxes[k].n);
        }
        assert(changes(a, b, b, w, h, 8, boxes, 4) == 0);
        double fraction = fraction_changed(a, b, w, h, 0, 0, w, h, 7);
        assert(fraction >= 0 && fraction <= 1);
        assert(fraction_changed(a, b, w, h, 0, 0, w + 1, h, 7) == 1.0);
    }
    assert(changes(a, b, NULL, 0, 0, 30, boxes, 4) == -1);
    assert(changes(a, b, NULL, 64, 64, 30, boxes, 0) == -1);
    assert(unpack_image(NULL, 0, b, 1, 1, 2) == 0);
    char result[128] = {0};
    assert(mandarin("文件", result, sizeof(result)) == 1);
    assert(result[0] != 0);
    printf("Native checks passed\n");
    return 0;
}
