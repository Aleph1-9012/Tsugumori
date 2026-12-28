// Read or set just the internal panel's backlight. Build against the
// running NVIDIA driver's headers so the NVKMS version handshake is exact.
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include "nvUnixVersion.h"
#include "nvkms-api.h"
#include "nvkms-ioctl.h"

static int request(int fd, enum NvKmsIoctlCommand command, void *data, size_t size)
{
    struct NvKmsIoctlParams params = {
        .cmd = command, .size = size, .address = (uintptr_t)data,
    };
    return ioctl(fd, NVKMS_IOCTL_IOWR, &params);
}

#define query(command, data) request(fd, NVKMS_IOCTL_##command, &(data), sizeof(data))

static int backlight(int fd, int percent)
{
    // The caller checks that this is the only NVIDIA GPU in the machine.
    struct NvKmsAllocDeviceParams alloc = {
        .request.versionString = NV_VERSION_STRING,
        .request.deviceId.rmDeviceId = 0,
    };
    if (query(ALLOC_DEVICE, alloc) < 0 ||
        alloc.reply.status != NVKMS_ALLOC_DEVICE_STATUS_SUCCESS || alloc.reply.numDisps != 1)
        return 1;

    NvKmsDeviceHandle gpu = alloc.reply.deviceHandle;
    NvKmsDispHandle display = alloc.reply.dispHandles[0];
    struct NvKmsQueryDispParams outputs = { .request = {gpu, display} };
    if (query(QUERY_DISP, outputs) < 0)
        return 1;

    NVDpyId panel = nvInvalidDpyId(), id;
    FOR_ALL_DPY_IDS(id, outputs.reply.validDpys) {
        struct NvKmsQueryDpyStaticDataParams info = { .request = {gpu, display, id} };
        if (query(QUERY_DPY_STATIC_DATA, info) < 0)
            return 1;
        if (!info.reply.mobileInternal)
            continue;
        if (!nvDpyIdIsInvalid(panel))
            return 1;
        panel = id;
    }
    if (nvDpyIdIsInvalid(panel))
        return 1;

    const enum NvKmsDpyAttribute attr = NV_KMS_DPY_ATTRIBUTE_BACKLIGHT_BRIGHTNESS;
    struct NvKmsGetDpyAttributeValidValuesParams caps = { .request = {gpu, display, panel, attr} };
    if (query(GET_DPY_ATTRIBUTE_VALID_VALUES, caps) < 0 ||
        !caps.reply.common.readable || !caps.reply.common.writable ||
        caps.reply.common.type != NV_KMS_ATTRIBUTE_TYPE_RANGE ||
        caps.reply.common.u.range.min != 0 || caps.reply.common.u.range.max != 100)
        return 1;

    if (percent > 0) {
        struct NvKmsSetDpyAttributeParams set = { .request = {gpu, display, panel, attr, percent} };
        if (query(SET_DPY_ATTRIBUTE, set) < 0)
            return 1;
    }
    struct NvKmsGetDpyAttributeParams get = { .request = {gpu, display, panel, attr} };
    if (query(GET_DPY_ATTRIBUTE, get) < 0 || get.reply.value < 0 || get.reply.value > 100)
        return 1;
    if (percent > 0 && get.reply.value != percent)
        return 1;
    printf("%d\n", (int)get.reply.value);
    return 0;
}

int main(int argc, char **argv)
{
    int percent = 0;
    if (argc == 2) {
        char *end;
        long value = strtol(argv[1], &end, 10);
        if (*end || value < 1 || value > 100)
            return 2;
        percent = (int)value;
    } else if (argc != 1) {
        return 2;
    }

    int fd = open("/dev/nvidia-modeset", O_RDWR | O_CLOEXEC);
    if (fd < 0)
        return 1;
    int result = backlight(fd, percent);
    close(fd);
    return result;
}
