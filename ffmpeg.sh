#!/bin/sh
set -e
cd "$(dirname "$0")"
FFMPEG=9.1 FFMPEG_SUM=1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433
DAV1D=1.6.0 DAV1D_SUM=bf6e056c1260cd0de03bacc41a49c738809750c7c3544ec2629070dc512562b7
system=$1
mkdir -p dist build/ffmpeg
top=$PWD
cd build/ffmpeg

get() {
  [ -f "$1" ] || curl -fsSL --retry 3 -o "$1" "$2"
  echo "$3  $1" | { sha256sum -c - 2>/dev/null || shasum -a 256 -c -; }
  tar xf "$1"
}
get "ffmpeg-$FFMPEG.tar.xz" "https://ffmpeg.org/releases/ffmpeg-$FFMPEG.tar.xz" "$FFMPEG_SUM"
get "dav1d-$DAV1D.tar.xz" "https://downloads.videolan.org/pub/videolan/dav1d/$DAV1D/dav1d-$DAV1D.tar.xz" "$DAV1D_SUM"

case $system in
  windows-x64)
    end=.exe
    cross="--cross-file dav1d-$DAV1D/package/crossfiles/x86_64-w64-mingw32.meson"
    set -- --target-os=mingw32 --arch=x86_64 --cross-prefix=x86_64-w64-mingw32- --extra-ldflags=-static
    ;;
  linux-*) set -- --extra-ldflags=-static ;;
  *) set -- ;;
esac

meson setup dav1d "dav1d-$DAV1D" $cross --prefix="$PWD/out" --libdir=lib --buildtype=release \
  --default-library=static -Denable_tools=false -Denable_tests=false
ninja -C dav1d install

cd "ffmpeg-$FFMPEG"
PKG_CONFIG_LIBDIR=$PWD/../out/lib/pkgconfig ./configure "$@" --pkg-config=pkg-config --pkg-config-flags=--static \
  --disable-autodetect --disable-debug --disable-doc --disable-network --disable-programs --enable-ffmpeg \
  --disable-avdevice --enable-libdav1d \
  --disable-encoders --enable-encoder=pgm \
  --disable-muxers --enable-muxer=image2pipe \
  --disable-protocols --enable-protocol=file,pipe \
  --disable-filters --enable-filter=scale,format,null,trim,transpose,hflip,vflip,rotate,anull,aformat,atrim,aresample
make -j"$(getconf _NPROCESSORS_ONLN)" ffmpeg$end
cp ffmpeg$end "$top/dist/ffmpeg-$FFMPEG-$system$end"
