// Hold a Wayland gamma control for one named output while the slider is dimmed.
// The compositor restores the original ramp when this client disconnects.
#define _GNU_SOURCE
#include <math.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>

// Wire signatures from wlr-gamma-control-unstable-v1 (version 1).
static const struct wl_message control_requests[] = {
    {"set_gamma", "h", NULL}, {"destroy", "", NULL},
};
static const struct wl_message control_events[] = {
    {"gamma_size", "u", NULL}, {"failed", "", NULL},
};
static const struct wl_interface control_type = {
    "zwlr_gamma_control_v1", 1, 2, control_requests, 2, control_events,
};
static const struct wl_interface *control_args[] = {&control_type, &wl_output_interface};
static const struct wl_message manager_requests[] = {
    {"get_gamma_control", "no", control_args}, {"destroy", "", NULL},
};
static const struct wl_interface manager_type = {
    "zwlr_gamma_control_manager_v1", 1, 2, manager_requests, 0, NULL,
};

static const char *target;
static struct wl_proxy *manager, *output;
static uint32_t ramp_size;
static int failed;

static int output_event(const void *data, void *proxy, uint32_t opcode,
                        const struct wl_message *msg, union wl_argument *args)
{
    if (strcmp(msg->name, "name") == 0 && strcmp(args[0].s, target) == 0) {
        if (output && output != proxy)
            failed = 1;
        output = proxy;
    }
    return 0;
}

static void global(void *data, struct wl_registry *registry, uint32_t id,
                   const char *type, uint32_t version)
{
    if (strcmp(type, manager_type.name) == 0) {
        manager = wl_registry_bind(registry, id, &manager_type, 1);
    } else if (strcmp(type, "wl_output") == 0 && version >= 4) {
        struct wl_proxy *proxy = wl_registry_bind(registry, id, &wl_output_interface, 4);
        if (!proxy || wl_proxy_add_dispatcher(proxy, output_event, NULL, (void *)(uintptr_t)id) < 0)
            failed = 1;
    }
}

static void removed(void *data, struct wl_registry *registry, uint32_t id)
{
    if (output && (uintptr_t)wl_proxy_get_user_data(output) == id)
        failed = 1;
}

static int gamma_event(const void *data, void *proxy, uint32_t opcode,
                       const struct wl_message *msg, union wl_argument *args)
{
    if (strcmp(msg->name, "gamma_size") == 0)
        ramp_size = args[0].u;
    else
        failed = 1;
    return 0;
}

static int apply(struct wl_proxy *control, int percent)
{
    size_t bytes = 3 * ramp_size * sizeof(uint16_t);
    int fd = memfd_create("output-brightness", MFD_CLOEXEC);
    if (fd < 0)
        return -1;
    if (ftruncate(fd, bytes) < 0) {
        close(fd);
        return -1;
    }
    uint16_t *ramp = mmap(NULL, bytes, PROT_WRITE, MAP_SHARED, fd, 0);
    if (ramp == MAP_FAILED) {
        close(fd);
        return -1;
    }

    // Approximate a linear-light adjustment with equal gain on all channels.
    double peak = UINT16_MAX * pow(percent / 100.0, 1.0 / 2.2);
    for (uint32_t i = 0; i < ramp_size; ++i) {
        uint16_t value = lround(peak * i / (ramp_size - 1));
        ramp[i] = ramp[i + ramp_size] = ramp[i + 2 * ramp_size] = value;
    }
    munmap(ramp, bytes);
    wl_proxy_marshal_flags(control, 0, NULL, 1, 0, fd);
    close(fd);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 2 || !argv[1][0])
        return 2;
    target = argv[1];
    struct wl_display *display = wl_display_connect(NULL);
    if (!display)
        return 1;
    struct wl_registry *registry = wl_display_get_registry(display);
    static const struct wl_registry_listener listener = {global, removed};
    if (!registry || wl_registry_add_listener(registry, &listener, NULL) < 0)
        return 1;
    // First roundtrip discovers globals, second receives each wl_output.name.
    if (wl_display_roundtrip(display) < 0 || wl_display_roundtrip(display) < 0 ||
        failed || !manager || !output)
        return 1;

    struct wl_proxy *control = wl_proxy_marshal_flags(manager, 0, &control_type, 1, 0,
                                                      NULL, output);
    if (!control || wl_proxy_add_dispatcher(control, gamma_event, NULL, NULL) < 0 ||
        wl_display_roundtrip(display) < 0 || failed || ramp_size < 2 || ramp_size > 65536)
        return 1;

    struct pollfd fds[] = {{STDIN_FILENO, POLLIN, 0}, {wl_display_get_fd(display), POLLIN, 0}};
    setvbuf(stdin, NULL, _IONBF, 0);
    char line[16];
    while (poll(fds, 2, -1) > 0) {
        if (fds[1].revents && (wl_display_dispatch(display) < 0 || failed))
            return 1;
        if (!fds[0].revents)
            continue;
        if (!fgets(line, sizeof(line), stdin))
            break;
        char *end;
        long percent = strtol(line, &end, 10);
        if (*end != '\n' || percent < 1 || percent > 100)
            return 2;
        if (apply(control, percent) < 0 || wl_display_roundtrip(display) < 0 || failed)
            return 1;
    }
    wl_display_disconnect(display);
    return 0;
}
