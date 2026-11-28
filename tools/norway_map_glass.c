/* Build: zig cc -target x86_64-windows-gnu -shared -O2 -Wall -Wextra
 *   norway_map_glass.c -o rf4-map-glass.dll -luser32 -lgdi32
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <windowsx.h>
#include <stdint.h>

typedef struct {
    uint8_t b, g, r, a;
} Pixel;

typedef struct {
    HWND owner;
    const wchar_t *label;
    HDC surface;
    HBITMAP bitmap;
    HGDIOBJ old_bitmap;
    HFONT font;
    Pixel *background;
    Pixel *pixels;
    int width, height, radius;
    BOOL hovered, pressed, finished;
    int choice;
} GlassMenu;

static HBITMAP bitmap_new(int width, int height, Pixel **pixels) {
    BITMAPINFO info = {0};
    info.bmiHeader.biSize = sizeof(info.bmiHeader);
    info.bmiHeader.biWidth = width;
    info.bmiHeader.biHeight = -height;
    info.bmiHeader.biPlanes = 1;
    info.bmiHeader.biBitCount = 32;
    info.bmiHeader.biCompression = BI_RGB;
    void *bits = NULL;
    HBITMAP bitmap = CreateDIBSection(NULL, &info, DIB_RGB_COLORS, &bits, NULL, 0);
    *pixels = bits;
    return bitmap;
}

static Pixel mean(const Pixel *first, int step, int count) {
    unsigned b = 0, g = 0, r = 0;
    for (int i = 0; i < count; ++i, first += step) {
        b += first->b;
        g += first->g;
        r += first->r;
    }
    return (Pixel){b / count, g / count, r / count, 0};
}

static void sample_glass(GlassMenu *menu, int x, int y, int blur, RECT bounds) {
    const int width = menu->width, height = menu->height;
    const int padded_width = width + 2 * blur;
    const int padded_height = height + 2 * blur;
    const int samples = 2 * blur + 1;
    HDC desktop = GetDC(NULL);
    HDC capture = CreateCompatibleDC(desktop);
    Pixel *input;
    HBITMAP bitmap = bitmap_new(padded_width, padded_height, &input);
    Pixel *horizontal = HeapAlloc(GetProcessHeap(), 0,
                                  (SIZE_T)width * padded_height * sizeof(Pixel));
    if (!desktop || !capture || !bitmap || !horizontal)
        goto cleanup;

    HGDIOBJ old = SelectObject(capture, bitmap);
    if (!old || old == HGDI_ERROR)
        goto cleanup;
    // Keep sampling within the game's client area, including near its edges.
    const int left = max(x - blur, bounds.left), top = max(y - blur, bounds.top);
    const int right = min(x + width + blur, bounds.right);
    const int bottom = min(y + height + blur, bounds.bottom);
    const int dx = left - x + blur, dy = top - y + blur;
    BOOL captured = BitBlt(capture, dx, dy, right - left, bottom - top,
                           desktop, left, top, SRCCOPY);
    GdiFlush();
    SelectObject(capture, old);
    if (!captured)
        goto cleanup;

    for (int row = 0; row < padded_height; ++row) {
        int source_y = min(max(row, dy), dy + bottom - top - 1);
        for (int col = 0; col < padded_width; ++col) {
            int source_x = min(max(col, dx), dx + right - left - 1);
            input[row * padded_width + col] = input[source_y * padded_width + source_x];
        }
    }
    for (int row = 0; row < padded_height; ++row)
        for (int col = 0; col < width; ++col)
            horizontal[row * width + col] = mean(input + row * padded_width + col, 1, samples);
    for (int row = 0; row < height; ++row)
        for (int col = 0; col < width; ++col)
            menu->background[row * width + col] = mean(horizontal + row * width + col, width, samples);

cleanup:
    if (horizontal) HeapFree(GetProcessHeap(), 0, horizontal);
    if (bitmap) DeleteObject(bitmap);
    if (capture) DeleteDC(capture);
    if (desktop) ReleaseDC(NULL, desktop);
}

static void paint_menu(GlassMenu *menu, HWND window) {
    PAINTSTRUCT ps;
    HDC dc = BeginPaint(window, &ps);
    const int w = menu->width, h = menu->height;
    for (int y = 0; y < h; ++y) {
        for (int x = 0; x < w; ++x) {
            Pixel bg = menu->background[y * w + x];
            unsigned grain = ((unsigned)(x * 57 + y * 97) ^ ((unsigned)x * y * 13)) % 5;
            unsigned light = grain + 4 * (h - y) / h + (menu->hovered ? 10 : 0);
            menu->pixels[y * w + x] = (Pixel){
                (bg.b * 43 + 49 * 57) / 100 + light,
                (bg.g * 43 + 34 * 57) / 100 + light,
                (bg.r * 43 + 24 * 57) / 100 + light, 0,
            };
        }
    }
    HRGN outline = CreateRoundRectRgn(0, 0, w, h, menu->radius, menu->radius);
    HBRUSH rim = CreateSolidBrush(menu->hovered ? RGB(153, 184, 203) : RGB(108, 136, 157));
    if (outline && rim) FrameRgn(menu->surface, outline, rim, 1, 1);
    if (rim) DeleteObject(rim);
    if (outline) DeleteObject(outline);

    RECT rect = {0, 0, w, h};
    HGDIOBJ old_font = menu->font ? SelectObject(menu->surface, menu->font) : NULL;
    SetBkMode(menu->surface, TRANSPARENT);
    SetTextColor(menu->surface, RGB(249, 253, 255));
    DrawTextW(menu->surface, menu->label, -1, &rect, DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX);
    if (old_font && old_font != HGDI_ERROR) SelectObject(menu->surface, old_font);
    BitBlt(dc, 0, 0, w, h, menu->surface, 0, 0, SRCCOPY);
    EndPaint(window, &ps);
}

static LRESULT CALLBACK glass_proc(HWND window, UINT message, WPARAM wparam, LPARAM lparam) {
    if (message == WM_NCCREATE) {
        const CREATESTRUCTW *create = (const CREATESTRUCTW *)lparam;
        SetWindowLongPtrW(window, GWLP_USERDATA, (LONG_PTR)create->lpCreateParams);
    }
    GlassMenu *menu = (GlassMenu *)GetWindowLongPtrW(window, GWLP_USERDATA);
    if (!menu) return DefWindowProcW(window, message, wparam, lparam);
    int x = GET_X_LPARAM(lparam), y = GET_Y_LPARAM(lparam);
    BOOL inside = x >= 0 && x < menu->width && y >= 0 && y < menu->height;
    switch (message) {
    case WM_MOUSEACTIVATE: return MA_NOACTIVATE;
    case WM_ERASEBKGND: return 1;
    case WM_PAINT: paint_menu(menu, window); return 0;
    case WM_MOUSEMOVE:
        if (inside != menu->hovered) {
            menu->hovered = inside;
            InvalidateRect(window, NULL, FALSE);
        }
        return 0;
    case WM_LBUTTONDOWN:
    case WM_RBUTTONDOWN:
        menu->pressed = inside;
        menu->finished = !inside;
        return 0;
    case WM_LBUTTONUP:
    case WM_RBUTTONUP:
        menu->choice = inside && menu->pressed;
        menu->finished = TRUE;
        return 0;
    case WM_CANCELMODE:
    case WM_CAPTURECHANGED:
    case WM_CLOSE:
        menu->finished = TRUE;
        return 0;
    case WM_TIMER:
        if (GetForegroundWindow() != menu->owner) menu->finished = TRUE;
        return 0;
    }
    return DefWindowProcW(window, message, wparam, lparam);
}

__declspec(dllexport) int TrackGlassPopup(HWND owner, int x, int y, const wchar_t *label) {
    if (GetForegroundWindow() != owner) return 0;
    HMODULE module;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                            GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                            (LPCWSTR)(ULONG_PTR)&glass_proc, &module)) return -1;
    const wchar_t *class_name = L"RF4LocalMapGlass";
    WNDCLASSEXW cls = {0};
    cls.cbSize = sizeof(cls);
    cls.style = CS_DROPSHADOW;
    cls.lpfnWndProc = glass_proc;
    cls.hInstance = module;
    cls.hCursor = LoadCursorW(NULL, MAKEINTRESOURCEW(32512));
    cls.lpszClassName = class_name;
    if (!RegisterClassExW(&cls) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) return -1;

    RECT client, bounds;
    if (!GetClientRect(owner, &client)) return -1;
    MapWindowPoints(owner, NULL, (POINT *)&client, 2);
    POINT anchor = {x, y};
    MONITORINFO monitor = {.cbSize = sizeof(monitor)};
    if (!GetMonitorInfoW(MonitorFromPoint(anchor, MONITOR_DEFAULTTONEAREST), &monitor) ||
        !IntersectRect(&bounds, &client, &monitor.rcWork)) return -1;
    int dpi = GetDpiForWindow(owner);
    if (dpi < 96) dpi = 96;
    GlassMenu menu = {
        .owner = owner, .label = label, .width = MulDiv(106, dpi, 96),
        .height = MulDiv(40, dpi, 96), .radius = MulDiv(16, dpi, 96),
    };
    if (bounds.right - bounds.left < menu.width || bounds.bottom - bounds.top < menu.height) return -1;
    int gap = MulDiv(8, dpi, 96);
    x = (x + gap + menu.width <= bounds.right) ? x + gap : x - gap - menu.width;
    y = (y + gap + menu.height <= bounds.bottom) ? y + gap : y - gap - menu.height;
    x = min(max(x, bounds.left), bounds.right - menu.width);
    y = min(max(y, bounds.top), bounds.bottom - menu.height);

    int choice = -1;
    menu.surface = CreateCompatibleDC(NULL);
    menu.bitmap = bitmap_new(menu.width, menu.height, &menu.pixels);
    menu.background = HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY,
                                (SIZE_T)menu.width * menu.height * sizeof(Pixel));
    if (!menu.surface || !menu.bitmap || !menu.background) goto cleanup;
    menu.old_bitmap = SelectObject(menu.surface, menu.bitmap);
    if (!menu.old_bitmap || menu.old_bitmap == HGDI_ERROR) goto cleanup;
    menu.font = CreateFontW(-MulDiv(16, dpi, 96), 0, 0, 0, FW_SEMIBOLD, FALSE, FALSE, FALSE,
                            DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
                            ANTIALIASED_QUALITY, DEFAULT_PITCH, L"Microsoft YaHei UI");
    sample_glass(&menu, x, y, MulDiv(8, dpi, 96), bounds);

    HWND window = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, class_name, label, WS_POPUP,
                                  x, y, menu.width, menu.height, owner, NULL, module, &menu);
    if (!window) goto cleanup;
    HRGN shape = CreateRoundRectRgn(0, 0, menu.width, menu.height, menu.radius, menu.radius);
    if (shape && !SetWindowRgn(window, shape, FALSE)) DeleteObject(shape);
    ReleaseCapture();
    ShowWindow(window, SW_SHOWNOACTIVATE);
    SetCapture(window);
    if (GetCapture() != window || !SetTimer(window, 1, 100, NULL)) {
        DestroyWindow(window);
        goto cleanup;
    }
    MSG msg;
    BOOL quit = FALSE;
    while (!menu.finished) {
        int status = GetMessageW(&msg, NULL, 0, 0);
        if (status <= 0) {
            quit = status == 0;
            break;
        }
        if (msg.message == WM_KEYDOWN) {
            if (msg.wParam == VK_ESCAPE || msg.wParam == VK_RETURN) {
                menu.choice = msg.wParam == VK_RETURN;
                break;
            }
        }
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    choice = menu.choice;
    if (GetCapture() == window) ReleaseCapture();
    DestroyWindow(window);
    if (quit) PostQuitMessage((int)msg.wParam);

cleanup:
    if (menu.old_bitmap && menu.old_bitmap != HGDI_ERROR) SelectObject(menu.surface, menu.old_bitmap);
    if (menu.font) DeleteObject(menu.font);
    if (menu.bitmap) DeleteObject(menu.bitmap);
    if (menu.surface) DeleteDC(menu.surface);
    if (menu.background) HeapFree(GetProcessHeap(), 0, menu.background);
    return choice;
}
