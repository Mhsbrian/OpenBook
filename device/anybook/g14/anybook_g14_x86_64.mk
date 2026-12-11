# Copyright (C) 2026 The OpenBook Authors
# SPDX-License-Identifier: Apache-2.0
#
# OpenBook for the ASUS ROG Zephyrus G14 2025, board GA403WR (Ryzen AI 9 HX 370, Radeon 890M; docs/HARDWARE.md):
# the generic PC product plus the G14's kernel, firmware, input devices and display. docs/g14-product.md.
#   lunch anybook_g14_x86_64-cp2a-userdebug

$(call inherit-product, device/anybook/common/pc/pc.mk)

include device/anybook/g14/kernel.mk
ifeq ($(wildcard $(OPENBOOK_G14_KERNEL_DIR)/firmware/firmware.mk),)
$(error G14 kernel and firmware not staged in $(OPENBOOK_G14_KERNEL_DIR): run scripts/g14-stage-kernel.sh)
endif

# linux-firmware subset for the GA403WR and the other AMD laptops the module set covers (ANAL-198), Radeon firmware
# for the Ryzen APU families back to Ryzen 2000 included (ANAL-564): the files of
# kernel/firmware/anybook-amd-subset.tsv and the licence files WHENCE cites, into /vendor/firmware.
ANYBOOK_G14_FIRMWARE_DIR := $(OPENBOOK_G14_KERNEL_DIR)/firmware/vendor/firmware
include $(OPENBOOK_G14_KERNEL_DIR)/firmware/firmware.mk
# GSP firmware for NVIDIA's open kernel modules in vendor_dlkm (ANAL-297): 85.3 MB under
# /vendor/firmware/nvidia/<version>/ with NVIDIA's licence, used under its own-use terms (images stay private).
# g14-stage-kernel.sh stages it whenever the kernel carries nvidia.ko, checked against
# kernel/firmware/anybook-nvidia-open.tsv; older kernels have neither.
ifneq ($(wildcard $(OPENBOOK_G14_KERNEL_DIR)/firmware-nvidia-open/firmware-nvidia-open.mk),)
ANYBOOK_G14_NVIDIA_FIRMWARE_DIR := $(OPENBOOK_G14_KERNEL_DIR)/firmware-nvidia-open/vendor/firmware
include $(OPENBOOK_G14_KERNEL_DIR)/firmware-nvidia-open/firmware-nvidia-open.mk
endif
# AOSP 17 imports some linux-firmware files itself (external/linux-firmware, at linux-firmware 0d347a3f, 2026-04-23),
# and Soong owns their /vendor/firmware paths whether or not a product installs them: a PRODUCT_COPY_FILES entry for
# the same path stops the build. For those paths the product takes AOSP's modules and drops the subset's copy
# (38c1a709, 2026-10):
# - 9 MediaTek MT7921/MT7922/MT7925 Wi-Fi and Bluetooth files; the subset's copies differ. ANAL-179 keeps AOSP's
#   (firmware build 20260414, the one the G14 loaded in live-001): docs/g14-audio-net.md.
# - 38 files of the cards loaded by hardware ID (ANAL-557): Intel Bluetooth (AX200/AX201, AX210/AX211, BE200),
#   iwlwifi for AX201 on QuZ, AX211 and BE200, RTL8822CU Bluetooth, r8152 and rtw88's 8822C. 16 of AOSP's copies
#   are older builds of the same file names, 22 are the same bytes. AOSP installs the iwlwifi files under
#   intel/iwlwifi/ with a link at the name the driver asks for, and rtl8822cu_config.bin as a link to
#   rtl8761bu_config.bin.
OPENBOOK_AOSP_FIRMWARE := \
    mediatek/BT_RAM_CODE_MT7922_1_1_hdr.bin \
    mediatek/BT_RAM_CODE_MT7961_1_2_hdr.bin \
    mediatek/WIFI_MT7922_patch_mcu_1_1_hdr.bin \
    mediatek/WIFI_MT7961_patch_mcu_1_2_hdr.bin \
    mediatek/WIFI_RAM_CODE_MT7922_1.bin \
    mediatek/WIFI_RAM_CODE_MT7961_1.bin \
    mediatek/mt7925/BT_RAM_CODE_MT7925_1_1_hdr.bin \
    mediatek/mt7925/WIFI_MT7925_PATCH_MCU_1_1_hdr.bin \
    mediatek/mt7925/WIFI_RAM_CODE_MT7925_1_1.bin \
    $(foreach n,0040-0041 0291-0291 19-0-0 19-0-1 19-0-4 19-16-4 19-240-1 19-240-4 19-32-0 19-32-1 19-32-4, \
        intel/ibt-$(n).sfi intel/ibt-$(n).ddc) \
    iwlwifi-QuZ-a0-hr-b0-77.ucode \
    iwlwifi-so-a0-gf-a0-89.ucode \
    iwlwifi-so-a0-gf-a0.pnvm \
    iwlwifi-gl-c0-fm-c0-101.ucode \
    iwlwifi-gl-c0-fm-c0.pnvm \
    rtl_bt/rtl8822cu_fw.bin \
    rtl_bt/rtl8822cu_config.bin \
    $(foreach n,8153a-2 8153a-3 8153a-4 8153b-2 8153c-1 8156a-2 8156b-2,rtl_nic/rtl$(n).fw) \
    rtw88/rtw8822c_fw.bin \
    rtw88/rtw8822c_wow_fw.bin
PRODUCT_COPY_FILES := $(filter-out $(addprefix %:$(TARGET_COPY_OUT_VENDOR)/firmware/,$(OPENBOOK_AOSP_FIRMWARE)),$(PRODUCT_COPY_FILES))
PRODUCT_PACKAGES += \
    linux_firmware_mt7921 \
    linux_firmware_mt7921-bt \
    linux_firmware_mt7922 \
    linux_firmware_mt7922-bt \
    linux_firmware_mt7925 \
    linux_firmware_mt7925-bt \
    linux_firmware_btusb-ibt_ax201 \
    linux_firmware_btusb-ibt_ax211 \
    linux_firmware_btusb-ibt_be200 \
    linux_firmware_iwlwifi-QuZ-a0-hr-b0-77 \
    linux_firmware_iwlwifi-so-a0-gf-a0-89 \
    linux_firmware_iwlwifi-so-a0-gf-a0-pnvm \
    linux_firmware_iwlwifi-gl-c0-fm-c0-101 \
    linux_firmware_iwlwifi-gl-c0-fm-c0-pnvm \
    linux_firmware_btusb-r8822cu \
    linux_firmware_r8152 \
    linux_firmware_rtw88-rtw8822c
PRODUCT_COPY_FILES += $(OPENBOOK_G14_KERNEL_DIR)/bzImage:kernel

# Built-in keyboard (ASUS N-KEY, USB 0b05:19b6) and touchpad (ELAN 04f3:3315, I2C HID). Marking them internal is
# what makes WM Shell put the panel into desktop mode on its own (docs/aosp-desktop.md). The firmware's WMI hotkeys
# (asus-nb-wmi, no USB IDs) get a layout by device name (ANAL-178).
PRODUCT_COPY_FILES += \
    device/anybook/g14/input/Vendor_0b05_Product_19b6.idc:$(TARGET_COPY_OUT_VENDOR)/usr/idc/Vendor_0b05_Product_19b6.idc \
    device/anybook/g14/input/Vendor_0b05_Product_19b6.kl:$(TARGET_COPY_OUT_VENDOR)/usr/keylayout/Vendor_0b05_Product_19b6.kl \
    device/anybook/g14/input/Vendor_04f3_Product_3315.idc:$(TARGET_COPY_OUT_VENDOR)/usr/idc/Vendor_04f3_Product_3315.idc \
    device/anybook/g14/input/Asus_WMI_hotkeys.kl:$(TARGET_COPY_OUT_VENDOR)/usr/keylayout/Asus_WMI_hotkeys.kl

# Graphics modes (ANAL-246): the G14's MUX may be switched between Eco and Hybrid; Ultimate is not available yet.
# Firmware writes stay off (no ro.vendor.openbook.gfx.fw_writes) until a release the owner approved turns them on.
PRODUCT_COPY_FILES += device/anybook/g14/gfx-stacks.conf:$(TARGET_COPY_OUT_VENDOR)/etc/openbook/gfx-stacks.conf
# The OpenBook Graphics app (ANAL-323): the modes, and Apps on the NVIDIA GPU: the on/off switch, the games rule and
# each app's choice (ANAL-327).
$(call inherit-product, device/anybook/common/gfx-mode/gfx-mode-app.mk)
# OpenBook NVK, the NVIDIA driver for apps (ANAL-327, docs/nvk-openbook.md): org.openbook.nvk in /vendor/app, with
# NVK for Vulkan and ANGLE on NVK for OpenGL ES, offered to apps once NVIDIA's driver drives the RTX in Hybrid.
$(call inherit-product, device/anybook/common/nvk/nvk.mk)

# 14" 2880x1800 OLED (Samsung ATNA40CU05-0): 243 ppi. 240 dpi gives a 1920x1200 dp desktop, as on Googlebook.
PRODUCT_VENDOR_PROPERTIES += ro.vendor.openbook.lcd_density=240

# Background blur (shade, Quick Settings, launcher, app launch), as Googlebook sets it and Cuttlefish already does
# (device/google/cuttlefish/shared/device.mk). SurfaceFlinger's RenderEngine draws it, on the GPU (SkiaGL on ANGLE
# on RADV); WM turns it off by itself in battery saver and at severe thermal status (ANAL-203, docs/googlebook-ui.md
# §2.3).
PRODUCT_VENDOR_PROPERTIES += ro.surface_flinger.supports_background_blur=1

PRODUCT_NAME := anybook_g14_x86_64
PRODUCT_DEVICE := anybook_g14
PRODUCT_BRAND := OpenBook
PRODUCT_MANUFACTURER := ASUS
PRODUCT_MODEL := OpenBook on ROG Zephyrus G14 (GA403WR)
PRODUCT_VENDOR_PROPERTIES += \
    ro.soc.manufacturer=AMD \
    ro.soc.model=Ryzen_AI_9_HX_370
