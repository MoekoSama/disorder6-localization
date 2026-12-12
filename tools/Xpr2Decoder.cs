using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Text;

class Xpr2Decoder {
    // Xbox 360 XGAddress2DTiledOffset (standard Xenos GPU micro/macro tiling)
    static int XGAddress2DTiledOffset(int x, int y, int width, int texelPitch) {
        int alignedWidth = (width + 31) & ~31;
        int logBpp = (texelPitch >> 2) + ((texelPitch >> 1) >> (texelPitch >> 2));
        int macro = ((x >> 5) + (y >> 5) * (alignedWidth >> 5)) << (logBpp + 7);
        int micro = (((x & 7) + ((y & 6) << 2)) << logBpp);
        int offset = macro + ((micro & ~15) << 1) + (micro & 15) + ((y & 8) << (3 + logBpp)) + ((y & 1) << 4);
        return (((offset & ~511) << 3) + ((offset & 448) << 2) + (offset & 63) +
                ((y & 16) << 7) + (((((y & 8) >> 2) + (x >> 3)) & 3) << 6)) >> logBpp;
    }

    static uint ReadBE32(byte[] d, int off) {
        return ((uint)d[off] << 24) | ((uint)d[off + 1] << 16) | ((uint)d[off + 2] << 8) | d[off + 3];
    }

    static ushort ReadBE16(byte[] d, int off) {
        return (ushort)((d[off] << 8) | d[off + 1]);
    }

    static void Main(string[] args) {
        string xprPath = args[0];
        string outDir = args[1];
        Directory.CreateDirectory(outDir);
        byte[] d = File.ReadAllBytes(xprPath);
        uint hdrSz = ReadBE32(d, 4);
        uint dataSz = ReadBE32(d, 8);
        uint numRes = ReadBE32(d, 12);
        int dataBase = 12 + (int)hdrSz;
        Console.WriteLine("XPR2: hdrSz=0x{0:X}, dataSz=0x{1:X}, numRes={2}, dataBase=0x{3:X}", hdrSz, dataSz, numRes, dataBase);

        for (int i = 0; i < numRes; i++) {
            string rtype = Encoding.ASCII.GetString(d, 16 + i * 16, 4);
            uint roff = ReadBE32(d, 16 + i * 16 + 4);
            uint rsz = ReadBE32(d, 16 + i * 16 + 8);
            uint nameOff = ReadBE32(d, 16 + i * 16 + 12);
            int npos = 12 + (int)nameOff;
            int nend = npos;
            while (nend < d.Length && d[nend] != 0) nend++;
            string name = Encoding.ASCII.GetString(d, npos, nend - npos);
            Console.WriteLine("  [{0}] type={1} name={2} roff=0x{3:X} rsz={4}", i, rtype, name, roff, rsz);

            if (rtype == "TX2D") {
                int hpos = 12 + (int)roff;
                // D3DTexture: 28 bytes base + 6 DWORDs GPUTEXTURE_FETCH_CONSTANT (at +28..+52)
                uint dw0 = ReadBE32(d, hpos + 28);
                uint dw1 = ReadBE32(d, hpos + 32);
                uint dw2 = ReadBE32(d, hpos + 36);
                uint dw3 = ReadBE32(d, hpos + 40);
                uint dw4 = ReadBE32(d, hpos + 44);
                uint dw5 = ReadBE32(d, hpos + 48);
                Console.WriteLine("    dw0={0:X8} dw1={1:X8} dw2={2:X8} dw3={3:X8} dw4={4:X8} dw5={5:X8}", dw0, dw1, dw2, dw3, dw4, dw5);

                // In Xbox 360 D3DTexture, Format[0..5] starts at +28 (dw0=0x00000400?) or +32 (dw1..dw5)?
                // Check: dw3 = 0x000A61FF -> Size.2D: Width=(dw3 & 0x1FFF)+1=512, Height=((dw3>>13)&0x1FFF)+1=84!
                // And dw2 = 0x0000004F: DataFormat = dw2 & 0x3F = 0x0F (GPUTEXTUREFORMAT_4_4_4_4), Endian=(dw2>>6)&3=1 (8in16), BaseAddress=(dw2>>12)<<12 = 0!
                // Wait: dw1 = 0x00020000: Tiled=(dw1>>31)=0? Or dw1 bit 17 = 1 (Type=2 -> 2D? No, Tiled is bit 31 of dw0! Wait: dw1=0x00020000 has Pitch = dw1>>22? No, dw0=0x00000400!).
                // Let's check Format starting at +32 (standard XDK D3DBaseTexture is 32 bytes: Common,RefCount,Fence,ReadFence,Identifier,BaseFlush,MipFlush,Format[6]!Wait 32+24=56, 52 bytes = 28+24!):
                // Offset +32 = dw1 (0x00020000): bits 0..1=Type(0?), bit 17=Tiled(1)? Actually in X360 GPUTEXTURE_FETCH_CONSTANT:
                // DWORD 0 (+28): Type(2), SignX(2), SignY(2), SignZ(2), SignW(2), ClampX(3), ClampY(3), ClampZ(3), Pitch(9), Tiled(1) -> wait BE bitfield!
                // Let's decode both Tiled AND Linear A4R4G4B4 (and check Endian 8in16 byte-swap) so we can verify visually!
                int width = (int)(dw2 & 0x1FFF) + 1;
                int height = (int)((dw2 >> 13) & 0x1FFF) + 1;
                int dataFmt = (int)(dw1 & 0x3F);
                int endian = (int)((dw1 >> 6) & 3);
                int tiled = (int)((dw0 >> 31) & 1);
                Console.WriteLine("    Parsed: {0}x{1} fmt=0x{2:X2} endian={3} tiled={4} (dataSz={5})", width, height, dataFmt, endian, tiled, dataSz);

                // Decode Tiled A4R4G4B4 (format 0x0F, 2 bpp, endian=1 -> 8in16 swap = little-endian u16!)
                using (var bmp = new Bitmap(width, height, PixelFormat.Format32bppArgb)) {
                    for (int y = 0; y < height; y++) {
                        for (int x = 0; x < width; x++) {
                            int idx = XGAddress2DTiledOffset(x, y, width, 2);
                            int off = dataBase + idx * 2;
                            if (off + 2 > d.Length) continue;
                            // endian=1 (GPUENDIAN_8IN16): swap bytes of each 16-bit word
                            ushort px = (endian == 1)
                                ? (ushort)((d[off] << 8) | d[off + 1])
                                : (ushort)(d[off] | (d[off + 1] << 8));
                            int b = ((px >> 0) & 0xF) * 17;
                            int g = ((px >> 4) & 0xF) * 17;
                            int r = ((px >> 8) & 0xF) * 17;
                            int a = ((px >> 12) & 0xF) * 17;
                            bmp.SetPixel(x, y, Color.FromArgb(a, r, g, b));
                        }
                    }
                    string outPng = Path.Combine(outDir, Path.GetFileNameWithoutExtension(xprPath) + "_" + name + "_tiled.png");
                    bmp.Save(outPng, ImageFormat.Png);
                    Console.WriteLine("    Saved: " + outPng);
                }

                // Also test non-tiled linear just in case to compare!
                using (var bmp = new Bitmap(width, height, PixelFormat.Format32bppArgb)) {
                    int pitch = ((width * 2) + 255) & ~255;
                    for (int y = 0; y < height; y++) {
                        for (int x = 0; x < width; x++) {
                            int off = dataBase + y * pitch + x * 2;
                            if (off + 2 > d.Length) continue;
                            ushort px = (ushort)((d[off] << 8) | d[off + 1]);
                            int b = ((px >> 0) & 0xF) * 17;
                            int g = ((px >> 4) & 0xF) * 17;
                            int r = ((px >> 8) & 0xF) * 17;
                            int a = ((px >> 12) & 0xF) * 17;
                            bmp.SetPixel(x, y, Color.FromArgb(a, r, g, b));
                        }
                    }
                    string outPng2 = Path.Combine(outDir, Path.GetFileNameWithoutExtension(xprPath) + "_" + name + "_linear.png");
                    bmp.Save(outPng2, ImageFormat.Png);
                    Console.WriteLine("    Saved: " + outPng2);
                }
            } else if (rtype == "USER") {
                // Dump raw FontData metadata
                int hpos = 12 + (int)roff;
                string outBin = Path.Combine(outDir, Path.GetFileNameWithoutExtension(xprPath) + "_" + name + ".bin");
                byte[] sub = new byte[rsz];
                Array.Copy(d, hpos, sub, 0, rsz);
                File.WriteAllBytes(outBin, sub);
                Console.WriteLine("    Saved USER resource: " + outBin);
            }
        }
    }
}
