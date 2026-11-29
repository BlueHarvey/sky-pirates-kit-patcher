/* Shared field tracker and 196x51 panel for the two native Kit builds. */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef __UINTPTR_TYPE__ address;

#ifndef __mips__
#define KIT_ABI __attribute__((ms_abi))
#define ACTORS 0x08
#define VM_FLAGS 0x10
#define FILE_WORK 0x40
#define SCRATCH_2 0x60
#define ACTOR_POSE 0xb8
#define CRYPT_FLAG 0x10
#define CRYPT_KILLS 0x14
#define CRYPT_POPULATION 0x18
#define SPEE_FLAG 0x0d
#define CRYPT_ACTOR 30
#define SPEE_ACTOR 19
#else
#define KIT_ABI
#define ACTORS 0x04
#define VM_FLAGS 0x08
#define FILE_WORK 0x2c
#define SCRATCH_2 0x3c
#define ACTOR_POSE 0x88
#define CRYPT_FLAG 4
#define CRYPT_KILLS 8
#define CRYPT_POPULATION 12
#define SPEE_FLAG 1
#endif

enum { WIDTH = 196, CHEST_WIDTH = 232, HEIGHT = 51, CRYPT_ROOM = 540, SPEE_ROOM = 154 };

struct MapPoint { u8 x, y; };
struct RareMap {
    int left, top, units_per_pixel;
    int count;
    struct MapPoint points[7];
    unsigned long long floor[42];
};

#include "rare_game_maps.h"

struct Surface {
    u32 *pixels;
    int first_row, last_row, width, scaled;
};

static const u8 letters[26][7] = {
    {14,17,17,31,17,17,17}, {30,17,17,30,17,17,30}, {14,17,16,16,16,17,14},
    {30,17,17,17,17,17,30}, {31,16,16,30,16,16,31}, {31,16,16,30,16,16,16},
    {14,17,16,23,17,17,14}, {17,17,17,31,17,17,17}, {14,4,4,4,4,4,14},
    {7,2,2,2,18,18,12}, {17,18,20,24,20,18,17}, {16,16,16,16,16,16,31},
    {17,27,21,21,17,17,17}, {17,25,21,19,17,17,17}, {14,17,17,17,17,17,14},
    {30,17,17,30,16,16,16}, {14,17,17,17,21,18,13}, {30,17,17,30,20,18,17},
    {15,16,16,14,1,1,30}, {31,4,4,4,4,4,4}, {17,17,17,17,17,17,14},
    {17,17,17,17,17,10,4}, {17,17,17,21,21,21,10}, {17,17,10,4,10,17,17},
    {17,17,10,4,4,4,4}, {31,1,2,4,8,16,31},
};
static const u8 numbers[10][7] = {
    {14,17,19,21,25,17,14}, {4,12,4,4,4,4,14}, {14,17,1,2,4,8,31},
    {30,1,1,14,1,1,30}, {2,6,10,18,31,2,2}, {31,16,16,30,1,1,30},
    {14,16,16,30,17,17,14}, {31,1,2,4,8,8,8}, {14,17,17,14,17,17,14},
    {14,17,17,15,1,1,14},
};
static const u8 percent[7] = {25,26,2,4,8,11,19};
static const u8 plus[7] = {0,4,4,31,4,4,0};
static const u8 dash[7] = {0,0,0,31,0,0,0};
static void pixel(const struct Surface *surface, int x, int y, u32 color)
{
    if ((unsigned)x >= (unsigned)surface->width || y < surface->first_row || y >= surface->last_row)
        return;
    y -= surface->first_row;
    if (!surface->scaled) {
        surface->pixels[y * surface->width + x] = color;
        return;
    }

    int top = y + y / 2;
    int left = x + x / 2;
    int stride = surface->width + surface->width / 2;
    for (int row = top; row <= top + (y & 1); row++)
        for (int col = left; col <= left + (x & 1); col++)
            surface->pixels[row * stride + col] = color;
}

static void text(const struct Surface *surface, int x, int y, const char *label, u32 color)
{
    for (; *label; label++, x += 6) {
        const u8 *glyph;
        if (*label >= 'A' && *label <= 'Z')
            glyph = letters[*label - 'A'];
        else if (*label >= '0' && *label <= '9')
            glyph = numbers[*label - '0'];
        else if (*label == '%')
            glyph = percent;
        else if (*label == '+')
            glyph = plus;
        else if (*label == '-')
            glyph = dash;
        else
            continue;
        for (int row = 0; row < 7; row++)
            for (int col = 0; col < 5; col++)
                if (glyph[row] & (16 >> col))
                    pixel(surface, x + col, y + row, color);
    }
}

static unsigned drop_roll(u32 *seed)
{
#ifdef __mips__
    /* Park–Miller. Fold the product at bit 31 to avoid a wide division. */
    const u32 modulus = 0x7fffffff;
    unsigned long long product = (unsigned long long)(*seed ? *seed : 0x12345987) * 16807;
    u32 next = (u32)(product >> 31) + ((u32)product & modulus);
    *seed = next >= modulus ? next - modulus : next;
    return *seed % 100;
#else
    /* The Steam engine combines bits from three 32-bit LCG steps. */
    u32 first = *seed * 1103515245u + 12345u;
    u32 second = first * 1103515245u + 12345u;
    u32 third = second * 1103515245u + 12345u;
    u32 draw = ((first >> 16 & 2047) << 20) | ((second >> 16 & 1023) << 10) | (third >> 16 & 1023);
    *seed = third;
    return draw % 100;
#endif
}

KIT_ABI void chest_draw_drop(u32 *pixels, int first, int count, u32 seed)
{
    const int scaled = sizeof(address) == 4;
    const struct Surface surface = {pixels, first, first + count, CHEST_WIDTH, scaled};
    const int old_stride = scaled ? WIDTH * 3 / 2 : WIDTH;
    const int stride = scaled ? CHEST_WIDTH * 3 / 2 : CHEST_WIDTH;
    const int rows = scaled ? (count * 3 + 1) / 2 : count;
    /* Expand the finished chest raster in place. Reverse both loops so
       every original pixel is read before its storage can be reused. */
    for (int y = rows - 1; y >= 0; y--) {
        for (int x = old_stride - 1; x >= 0; x--)
            pixels[y * stride + x] = pixels[y * old_stride + x];
        for (int x = old_stride; x < stride; x++)
            pixels[y * stride + x] = 0x80251a14;
    }

    text(&surface, 199, 4, "DROP", 0x80a0a0a0);
    for (int i = 0; i < 4; i++) {
        /* The local seed advances once per row, starting at the next draw. */
        unsigned roll = drop_roll(&seed);
        int y = 13 + 9 * i;
        char index[] = "+0";
        char label[] = "00%";
        index[1] += i;
        label[0] += roll / 10;
        label[1] += roll % 10;
        text(&surface, 199, y, index, 0x80a0a0a0);
        text(&surface, 213, y, label, i == 0 ? 0x808ceaf8 : 0x80f6ffff);
    }
}

static const void *pointer(const void *base, int offset)
{
    return *(const void *const *)((const u8 *)base + offset);
}

/* Neither the pose nor an actor-table slot alone identifies the zone. The
   script check also keeps the panel out of Trial Mode encounters. */
static int valid_script(const u32 *script, int crypt)
{
    if (!script || script[0] != 0x8000000b || script[3] < 0x90 || script[3] > 0xf0)
        return 0;
    const char *name = (const char *)script + script[3];
    const char *expected = crypt ? "mfr_a02.src" : "frs_a04.src";
    for (int i = 0; expected[i]; i++)
        if (name[i] != expected[i])
            return 0;
    return name[11] == 0;
}

static const u32 *rare_pose(const u8 *vm, int actor_index)
{
    const address *actors = pointer(vm, ACTORS);
    if (!actors || *(const u32 *)actors <= (u32)actor_index)
        return 0;
    const u8 *actor = (const u8 *)actors[1 + actor_index];
    if (!actor || actor[3] >> 5 != 3)
        return 0;
    return pointer(actor, ACTOR_POSE);
}

/* Decode the game's single-precision values in 1/256-unit increments. The
   same integer projection works on the EE and on Steam. */
static int fixed_value(u32 bits)
{
    unsigned exponent = (bits >> 23) & 255;
    if (exponent < 119 || exponent > 142)
        return 0;
    int magnitude = ((bits & 0x7fffff) | 0x800000) >> (142 - exponent);
    return bits >> 31 ? -magnitude : magnitude;
}

static void dot(const struct Surface *surface, int x, int y, u32 color)
{
    pixel(surface, x, y, color);
    pixel(surface, x - 1, y, color);
    pixel(surface, x + 1, y, color);
    pixel(surface, x, y - 1, color);
    pixel(surface, x, y + 1, color);
}

/* Keep the field state independent of the game objects that the field thread
   can dispose during a transition. */
enum { VISIBLE = 1 << 28, CRYPT = 1 << 27, READY = 1 << 26,
       PASSED = 1 << 25, ELIGIBLE = 1 << 24 };

KIT_ABI u32 rare_capture(int room, const u8 *vm)
{
    const int crypt = room == CRYPT_ROOM;
    if (!crypt && room != SPEE_ROOM)
        return 0;
    u32 state = VISIBLE | (crypt ? CRYPT : 0);
    const u8 *file = vm ? pointer(vm, FILE_WORK) : 0;
    const u8 *scratch = vm ? pointer(vm, SCRATCH_2) : 0;
    if (!file || !scratch || !(vm[VM_FLAGS] & 1) || !valid_script(pointer(vm, 0), crypt))
        return state;

    const int passed = file[crypt ? CRYPT_FLAG : SPEE_FLAG] == 1;
    unsigned progress = 0;
    if (crypt) {
        int kills = fixed_value(*(const u32 *)(file + CRYPT_KILLS));
        int total = fixed_value(*(const u32 *)(file + CRYPT_POPULATION));
        if (kills > 0 && total > 0)
            progress = (unsigned)kills * 100 / (unsigned)total;
    }
    const int eligible = crypt ? progress > 60 : scratch[0x41] != 0;
    state |= READY | (passed ? PASSED : 0) | (eligible ? ELIGIBLE : 0);
    state |= progress <= 999 ? progress : 999;

    const struct RareMap *map = crypt ? &crypt_map : &spee_map;
    const u32 *pose = passed ? rare_pose(vm, crypt ? CRYPT_ACTOR : SPEE_ACTOR) : 0;
    if (pose) {
        int x = fixed_value(pose[0]);
        int z = fixed_value(pose[2]);
        if ((x || z) && x >= map->left && z >= map->top) {
            int column = (x - map->left) / map->units_per_pixel;
            int row = (z - map->top) / map->units_per_pixel;
            if (column < 44 && row < 42)
                state |= ((u32)column + 1) << 10 | ((u32)row + 1) << 16;
        }
    }
    return state;
}

typedef int (KIT_ABI *RngPeek)(int offset, u32 *raw);

KIT_ABI u32 rare_predict(RngPeek peek)
{
    u32 rolls = 0;
    for (int offset = 0; offset < 4; offset++) {
        u32 raw;
        /* Field command rand_29 scales the raw word by the requested range
           and takes the high word of the product. */
        u32 roll = peek(offset, &raw) ? (u32)((unsigned long long)raw * 100 >> 32) : 255;
        rolls |= roll << (8 * offset);
    }
    return rolls;
}

KIT_ABI void rare_draw(u32 *pixels, int first, int count, u32 state, u32 rolls)
{
    const struct Surface surface = {pixels, first, first + count <= HEIGHT ? first + count : HEIGHT,
        WIDTH, sizeof(address) == 4};
    const u32 white = 0x80f6ffff, grey = 0x80a0a0a0, teal = 0x80a98548;
    const u32 gold = 0x8037d9ff, green = 0x808eefa5;
    const int crypt = (state & CRYPT) != 0;
    const struct RareMap *map = crypt ? &crypt_map : &spee_map;
    const int map_x = 149, map_y = 4;

    for (int y = surface.first_row; y < surface.last_row; y++)
        for (int x = 0; x < WIDTH; x++)
            pixel(&surface, x, y, 0x80251a14);

    text(&surface, 4, 3, "RARE GAME TRACKER", teal);
    text(&surface, 4, 13, crypt ? "CRYPT BUNNY  20%" : "SPEE  15%", white);

    if (!(state & READY)) {
        text(&surface, 4, 23, "WAITING FOR ZONE", grey);
        return;
    }

    if (crypt) {
        unsigned progress = state & 1023;
        char label[] = "000% DEFEATED";
        label[0] = '0' + progress / 100;
        label[1] = '0' + progress / 10 % 10;
        label[2] = '0' + progress % 10;
        text(&surface, 4, 23, label + (progress < 100) + (progress < 10), grey);
    } else {
        text(&surface, 4, 23, state & ELIGIBLE ? "WYRDHARE DEFEATED" : "DEFEAT A WYRDHARE", grey);
    }

    text(&surface, 4, 33, state & PASSED ? "SPAWN ROLL PASSED" : state & ELIGIBLE ?
        "NO SUCCESSFUL ROLL" : crypt ? "NEED OVER 60%" : "WAITING FOR KILL", state & PASSED ? green : white);

    const int px = (int)(state >> 10 & 63) - 1;
    const int py = (int)(state >> 16 & 63) - 1;
    text(&surface, 4, 43, px >= 0 ? "GREEN  ENEMY" : "GOLD  SPAWN POINTS", px >= 0 ? green : gold);

    const unsigned threshold = crypt ? 20 : 15;
    text(&surface, 117, 3, "ROLL", teal);
    for (int offset = 0; offset < 4; offset++, rolls >>= 8) {
        unsigned roll = rolls & 255;
        char index[] = "+0";
        index[1] += offset;
        text(&surface, 114, 13 + 10 * offset, index, grey);
        char label[] = "--%";
        if (roll < 100) {
            label[0] = '0' + roll / 10;
            label[1] = '0' + roll % 10;
        }
        text(&surface, 128, 13 + 10 * offset, label, roll < threshold ? green : white);
    }

    for (int y = 0; y < 42; y++)
        for (int x = 0; x < 44; x++)
            if ((map->floor[y] >> x) & 1)
                pixel(&surface, map_x + x, map_y + y, teal);
    for (int i = 0; i < map->count; i++)
        dot(&surface, map_x + map->points[i].x, map_y + map->points[i].y, gold);
    if (px >= 0)
        dot(&surface, map_x + px, map_y + py, green);
}
