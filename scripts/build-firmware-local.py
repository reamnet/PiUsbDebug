#!/usr/bin/env python3
"""Offline AVR build using an installed compiler, Arduino AVR core, SparkFun variant, and Mouse library.
Equivalent hardware target to SparkFun:avr:promicro:cpu=16MHzatmega32U4. Does not flash hardware.
"""
import argparse
import pathlib
import subprocess

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--tool-bin', type=pathlib.Path, required=True)
p.add_argument('--core', type=pathlib.Path, required=True, help='Arduino AVR hardware root containing cores/arduino')
p.add_argument('--variant', type=pathlib.Path, required=True, help='SparkFun variants/promicro')
p.add_argument('--mouse', type=pathlib.Path, required=True, help='Official Arduino Mouse library root')
a = p.parse_args()
root = pathlib.Path(__file__).resolve().parents[1]
out = root / 'artifacts/firmware'
out.mkdir(parents=True, exist_ok=True)
includes = [a.core/'cores/arduino', a.variant, a.core/'libraries/HID/src', a.core/'libraries/EEPROM/src', a.mouse/'src', root/'firmware/HWAutoClick']
flags = ['-Os', '-g', '-ffunction-sections', '-fdata-sections', '-flto', '-mmcu=atmega32u4', '-DF_CPU=16000000L', '-DARDUINO=10819', '-DARDUINO_AVR_PROMICRO', '-DARDUINO_ARCH_AVR', '-DUSB_VID=0x1B4F', '-DUSB_PID=0x9206', '-DUSB_MANUFACTURER="SparkFun"', '-DUSB_PRODUCT="SparkFun Pro Micro"']
flags += [f'-I{x.resolve()}' for x in includes]
objects = []
sources = sorted((a.core/'cores/arduino').glob('*')) + [a.core/'libraries/HID/src/HID.cpp', a.mouse/'src/Mouse.cpp', root/'firmware/HWAutoClick/HWAutoClick.ino']
for i, source in enumerate(sources):
    ext = source.suffix
    if ext not in ('.c', '.cpp', '.S', '.ino'):
        continue
    obj = out / f'{i}-{source.name}.o'
    compiler = 'avr-gcc' if ext in ('.c', '.S') else 'avr-g++'
    extra = ['-std=gnu11'] if ext == '.c' else ['-x', 'assembler-with-cpp'] if ext == '.S' else ['-std=gnu++11', '-fno-exceptions', '-fno-threadsafe-statics', '-fpermissive']
    if ext == '.ino': extra += ['-x', 'c++', '-include', 'Arduino.h']
    subprocess.run([str(a.tool_bin/compiler), *flags, *extra, '-c', str(source), '-o', str(obj)], check=True)
    objects.append(str(obj))
elf = out/'HWAutoClick.elf'
subprocess.run([str(a.tool_bin/'avr-gcc'), '-Os', '-flto', '-mmcu=atmega32u4', '-Wl,--gc-sections', *objects, '-lm', '-o', str(elf)], check=True)
subprocess.run([str(a.tool_bin/'avr-objcopy'), '-O', 'ihex', '-R', '.eeprom', str(elf), str(out/'HWAutoClick.hex')], check=True)
subprocess.run([str(a.tool_bin/'avr-size'), str(elf)], check=True)
print('Built Pro Micro 5V/16MHz firmware; no hardware was flashed.')
