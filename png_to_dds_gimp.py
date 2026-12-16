# SPDX-FileCopyrightText: 2026 Apostolos Bouzalas
# SPDX-License-Identifier: MIT

"""
Turns texture images into Detis .dds files (legacy DXT1/DXT5
with a full mip chain), like the textures that ship with the engine.

Don't run this file directly: mixamo_to_detis.ps1 starts gimp-console with it.
It reads its arguments from environment variables:

    DDS_FILES    the images to convert, separated by |
    DDS_OUT_DIR  existing folder for the .dds files
    DDS_LOG      log file (GIMP's batch mode swallows stdout)

This script checks no files or folders: mixamo_to_detis.ps1 picks the images
(only *_albedo and *_normal ones whose .dds is missing or not newer) and creates the folder.

The file name suffix picks the settings:
    *_albedo  -> BC1 (DXT1), sRGB mips. BC3 (DXT5) if the alpha channel is really used.
    *_normal  -> BC1 (DXT1), linear mips, no channel swizzle.
    *_specular is skipped (mixamo_to_detis.ps1 doesn't pick it): Detis materials
    have no specular map slot.

The last log line is "done: <n> converted, <n> failed", which mixamo_to_detis.ps1 reads.
"""

import os
import traceback

import gi
gi.require_version("Gimp", "3.0")
from gi.repository import Gimp, Gio


IMAGE_FILES = [path for path in os.environ["DDS_FILES"].split("|") if path]
OUTPUT_FOLDER = os.environ["DDS_OUT_DIR"]
LOG_FILE = open(os.environ["DDS_LOG"], "w", encoding="utf-8")


def log(message):
    """Write a line to the log file right away.

    Args:
        message: The line, without a newline.
    """
    LOG_FILE.write(message + "\n")
    LOG_FILE.flush()


def next_power_of_two(n):
    """Find the smallest power of two that is n or more.

    Args:
        n: A positive whole number.

    Returns:
        The power of two.
    """
    power = 1
    while power < n:
        power *= 2

    return power


def alpha_is_used(layer):
    """Check whether a layer really uses its alpha channel.

    Args:
        layer: The image layer.

    Returns:
        True if the layer has an alpha channel and some pixels are not fully opaque.
    """
    if not layer.has_alpha():
        return False

    # histogram() returns (success, mean, std_dev, median, pixels, count, percentile).
    # GIMP 3 gives the mean in 0..1.
    mean_alpha = layer.histogram(Gimp.HistogramChannel.ALPHA, 0.0, 1.0)[1]
    return mean_alpha < 0.999


def load_image(path):
    """Load an image, scale it up to power-of-two sides and merge its layers into one.

    Args:
        path: Image file path.

    Returns:
        The GIMP image. The caller deletes it.
    """
    image = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(path))

    width, height = image.get_width(), image.get_height()
    new_width, new_height = next_power_of_two(width), next_power_of_two(height)
    if (new_width, new_height) != (width, height):
        image.scale(new_width, new_height)
        log("  scaled %dx%d -> %dx%d" % (width, height, new_width, new_height))

    if len(image.get_layers()) > 1:
        image.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)

    return image


def export_dds(image, dds_path, compression, is_colour):
    """Export an image as .dds with GIMP's DDS plug-in and a full mip chain.

    Args:
        image: The GIMP image.
        dds_path: .dds file path to write.
        compression: "bc1" (DXT1) or "bc3" (DXT5).
        is_colour: True for colour textures: perceptual compression and sRGB mips.

    Raises:
        RuntimeError: The plug-in failed.
    """
    export = Gimp.get_pdb().lookup_procedure("file-dds-export")
    config = export.create_config()
    config.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    config.set_property("image", image)
    config.set_property("file", Gio.File.new_for_path(dds_path))
    config.set_property("compression-format", compression)
    config.set_property("perceptual-metric", is_colour)
    config.set_property("save-type", "layer")
    config.set_property("flip-image", False)
    config.set_property("mipmaps", "generate")
    config.set_property("mipmap-filter", "default")
    config.set_property("mipmap-wrap", "default")
    config.set_property("gamma-correct", is_colour)
    config.set_property("srgb", is_colour)
    config.set_property("preserve-alpha-coverage", False)

    # The first value of the result is the status.
    status = export.run(config).index(0)
    if status != Gimp.PDBStatusType.SUCCESS:
        raise RuntimeError("file-dds-export failed: %s" % status)


def convert(image_path, dds_path, kind):
    """Convert one image to .dds.

    Albedo images with a used alpha channel become BC3, everything else BC1.

    Args:
        image_path: Image file path.
        dds_path: .dds file path to write.
        kind: "albedo" or "normal".
    """
    image = load_image(image_path)
    layer = image.get_layers()[0]

    transparent = kind == "albedo" and alpha_is_used(layer)
    if not transparent:
        # Flattening removes the alpha channel, so DXT1 gets no holes.
        image.flatten()

    compression = "bc3" if transparent else "bc1"
    export_dds(image, dds_path, compression, is_colour=(kind == "albedo"))

    log("  %s %dx%d %s -> %s" % (kind, image.get_width(), image.get_height(), compression.upper(), dds_path))
    image.delete()


def main():
    """Convert every image in DDS_FILES and log the "done:" line.

    A failed image is logged with its traceback and the rest still run.
    """
    converted = 0
    failed = 0

    for image_path in IMAGE_FILES:
        file_name = os.path.basename(image_path)
        stem = os.path.splitext(file_name)[0]
        kind = "albedo" if stem.lower().endswith("_albedo") else "normal"
        dds_path = os.path.join(OUTPUT_FOLDER, stem + ".dds")

        log("convert %s" % file_name)
        try:
            convert(image_path, dds_path, kind)
            converted += 1
        except Exception:
            log(traceback.format_exc())
            failed += 1

    log("done: %d converted, %d failed" % (converted, failed))


main()
LOG_FILE.close()
