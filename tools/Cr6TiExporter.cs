using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;

class Cr6TiExporter {
    struct BitReader {
        public byte[] Data;
        public int Pos;
        public int End;
        public byte BitTemp;
        public byte BitDelta;

        public BitReader(byte[] data, int start, int end) {
            Data = data; Pos = start; End = end; BitTemp = 0; BitDelta = 0;
        }

        public bool ReadBit() {
            if (BitDelta == 0) {
                if (Pos >= End) return false;
                BitTemp = Data[Pos++];
            }
            bool b = (BitTemp & 1) != 0;
            BitTemp = (byte)(BitTemp >> 1);
            BitDelta = (byte)((BitDelta + 1) & 7);
            return b;
        }

        public uint ReadUnsigned() {
            if (!ReadBit()) return 0;
            uint t = 1;
            for (int guard = 0; guard < 28; guard++) {
                t = (t << 1) | (uint)(ReadBit() ? 1 : 0);
                if (!ReadBit()) break;
            }
            return t - 1;
        }

        public int ReadSigned() {
            if (!ReadBit()) return 0;
            int s = 1 - (ReadBit() ? 1 : 0) * 2;
            int t = 1;
            for (int i = 0; i < 6; i++) {
                if (!ReadBit()) break;
                t = (t << 1) | (ReadBit() ? 1 : 0);
            }
            return s * t;
        }
    }

    static byte ClampU(int x) { return x < 0 ? (byte)0 : (x > 255 ? (byte)255 : (byte)x); }
    static sbyte ClampI(int x) { return x < -128 ? (sbyte)-128 : (x > 127 ? (sbyte)127 : (sbyte)x); }

    static byte[] DecodeCr6Ti(byte[] rio, int off, out int W, out int H, out uint flags, out uint depth, out uint dataSize) {
        // off points to [00 03][45 00 00 00][W1][H1][00000000][W2][H2][flags][depth][u5][u6][objref 3B][dataSize][u7][u8][stream...]
        W = BitConverter.ToUInt16(rio, off + 14);
        H = BitConverter.ToUInt16(rio, off + 16);
        flags = BitConverter.ToUInt32(rio, off + 18);
        depth = BitConverter.ToUInt32(rio, off + 22);
        // ObjRef at +29: RugpObject.cs ReadObjRef reads 1 byte or 3 bytes; in our dumps +29 is 05 00 00 -> dataSize at +32, u7 +36, u8 +40, stream +44
        dataSize = BitConverter.ToUInt32(rio, off + 32);
        int streamStart = off + 44;
        int streamEnd = Math.Min(rio.Length, streamStart + (int)dataSize + 16);

        byte[] bgra = new byte[W * H * 4];
        byte[] sR = new byte[W], sG = new byte[W], sB = new byte[W], sA = new byte[W];
        var br = new BitReader(rio, streamStart, streamEnd);
        uint fl = flags & 0xFF;

        int w = W, h = H;
        Action<int, int, byte, byte, byte, byte> setPx = (x, y, r, g, b, a) => {
            if (x < 0 || x >= w) return;
            sR[x] = r; sG[x] = g; sB[x] = b; sA[x] = a;
            int idx = (y * w + x) * 4;
            // In RugpObject.cs _Interleave(), channel 0 is _dataR (=B in BGRA) and channel 2 is _dataB (=R in BGRA).
            bgra[idx] = r; bgra[idx + 1] = g; bgra[idx + 2] = b; bgra[idx + 3] = a;
        };

        if (fl == 2) {
            if ((depth & 0x04) != 0) {
                // Opaque1
                for (int y = 0; y < H; y++) {
                    int count = -1, r = 0, g = 0, b = 0, dr = 0, dg = 0, db = 0, x = 0;
                    while (x < W) {
                        if (count == -1) count = (int)br.ReadUnsigned();
                        if (br.ReadBit()) {
                            r = sR[x]; g = sG[x]; b = sB[x]; dr = dg = db = 0;
                        } else {
                            int t = ClampU(g + dg * 2) - g;
                            dg = ClampI(br.ReadSigned() + t / 2);
                            dr = db = dg;
                            r = ClampU(r + dr * 2);
                            g = ClampU(g + dg * 2);
                            b = ClampU(b + db * 2);
                            r = ClampU(r + br.ReadSigned() * 2);
                            b = ClampU(b + br.ReadSigned() * 2);
                        }
                        setPx(x, y, (byte)r, (byte)g, (byte)b, 255);
                        x++; count--;
                        if (count == -1 && x < W) {
                            uint n = br.ReadUnsigned() + 1;
                            for (uint i = 0; i < n && x < W; i++) {
                                setPx(x, y, (byte)r, (byte)g, (byte)b, 255);
                                x++;
                            }
                            dr = dg = db = 0;
                        }
                    }
                }
            } else {
                // Opaque2
                int rdepth = (int)(depth >> 8) & 0xFF;
                int gdepth = (int)(depth >> 16) & 0xFF;
                int bdepth = (int)(depth >> 24) & 0xFF;
                for (int y = 0; y < H; y++) {
                    int count = -1, r = 0, g = 0, b = 0, x = 0;
                    while (x < W) {
                        if (count < 0) count = (int)br.ReadUnsigned();
                        if (br.ReadBit()) {
                            r = sR[x]; g = sG[x]; b = sB[x];
                        } else {
                            int d = br.ReadSigned() << (8 - gdepth);
                            r = ClampU(r + d); g = ClampU(g + d); b = ClampU(b + d);
                            r = (byte)(ClampU(r + (br.ReadSigned() << (8 - rdepth))) & (0x100 - (1 << (8 - rdepth))));
                            g = (byte)(g & (0x100 - (1 << (8 - gdepth))));
                            b = (byte)(ClampU(b + (br.ReadSigned() << (8 - bdepth))) & (0x100 - (1 << (8 - bdepth))));
                        }
                        setPx(x, y, (byte)r, (byte)g, (byte)b, 255);
                        x++; count--;
                        if (count < 0 && x < W) {
                            uint n = br.ReadUnsigned() + 1;
                            for (uint i = 0; i < n && x < W; i++) {
                                setPx(x, y, (byte)r, (byte)g, (byte)b, 255);
                                x++;
                            }
                        }
                    }
                }
            }
        } else if (fl == 3) {
            // Transparent
            for (int y = 0; y < H; y++) {
                int x = 0, ta = 0, dg = 0, r = 0, g = 0, b = 0, samea = 0, samef = 0, a = 0;
                bool f = true;
                while (x < W) {
                    samea--;
                    if (samea < 0) {
                        int q = br.ReadSigned();
                        ta += q;
                        if (ta == 0) {
                            uint n = br.ReadUnsigned();
                            for (uint i = 0; i <= n && x < W; i++) {
                                setPx(x, y, 0, 0, 0, 0);
                                x++;
                            }
                            continue;
                        }
                        if (ta == 32) samea = (int)br.ReadUnsigned();
                        a = ClampU(ta * 8);
                    }
                    samef--;
                    if (samef < 0) {
                        f = !f;
                        samef = (int)br.ReadUnsigned();
                        dg = 0;
                    }
                    if (f) {
                        if (samea < samef) {
                            setPx(x, y, (byte)r, (byte)g, (byte)b, (byte)a);
                            x++;
                        } else {
                            if (samef > 0) samea -= samef;
                            for (int i = 0; i <= samef && x < W; i++) {
                                setPx(x, y, (byte)r, (byte)g, (byte)b, (byte)a);
                                x++;
                            }
                            samef = 0;
                        }
                    } else {
                        if (br.ReadBit()) {
                            r = sR[x]; g = sG[x]; b = sB[x];
                            setPx(x, y, (byte)r, (byte)g, (byte)b, (byte)a);
                            x++; dg = 0;
                        } else {
                            int tg = ClampU(g + dg * 2) - g;
                            if (tg < -128) tg += 256;
                            if (tg > 127) tg -= 256;
                            dg = ClampI(tg / 2 + br.ReadSigned());
                            r = ClampU(r + dg * 2 + br.ReadSigned() * 2) & 0xFE;
                            g = ClampU(g + dg * 2) & 0xFE;
                            b = ClampU(b + dg * 2 + br.ReadSigned() * 2) & 0xFE;
                            setPx(x, y, (byte)r, (byte)g, (byte)b, (byte)a);
                            x++;
                        }
                    }
                }
            }
        } else {
            return null;
        }
        return bgra;
    }

    static void SaveBGRA(byte[] bgra, int W, int H, string path) {
        using (var bmp = new Bitmap(W, H, PixelFormat.Format32bppArgb)) {
            var rect = new Rectangle(0, 0, W, H);
            BitmapData bd = bmp.LockBits(rect, ImageLockMode.WriteOnly, PixelFormat.Format32bppArgb);
            try {
                for (int y = 0; y < H; y++) {
                    Marshal.Copy(bgra, y * W * 4, IntPtr.Add(bd.Scan0, y * bd.Stride), W * 4);
                }
            } finally {
                bmp.UnlockBits(bd);
            }
            bmp.Save(path, ImageFormat.Png);
        }
    }

    static void SaveGray8(byte[] data, int off, int W, int H, string path) {
        using (var bmp = new Bitmap(W, H, PixelFormat.Format8bppIndexed)) {
            ColorPalette pal = bmp.Palette;
            for (int i = 0; i < 256; i++) pal.Entries[i] = Color.FromArgb(255, i, i, i);
            bmp.Palette = pal;
            var rect = new Rectangle(0, 0, W, H);
            BitmapData bd = bmp.LockBits(rect, ImageLockMode.WriteOnly, PixelFormat.Format8bppIndexed);
            try {
                for (int y = 0; y < H; y++) {
                    Marshal.Copy(data, off + y * W, IntPtr.Add(bd.Scan0, y * bd.Stride), W);
                }
            } finally {
                bmp.UnlockBits(bd);
            }
            bmp.Save(path, ImageFormat.Png);
        }
    }

    static void RunPlatform(string label, string rioPath, string outCr6, string outCr8, string manifestPath) {
        var sw = System.Diagnostics.Stopwatch.StartNew();
        Directory.CreateDirectory(outCr6);
        Directory.CreateDirectory(outCr8);
        byte[] rio = File.ReadAllBytes(rioPath);
        int N = rio.Length;

        // 1. Find all Cr6Ti
        var cr6List = new List<int>();
        for (int i = 0; i <= N - 48; i++) {
            if (rio[i] == 0x00 && rio[i+1] == 0x03 && rio[i+2] == 0x45 && rio[i+3] == 0x00 && rio[i+4] == 0x00 && rio[i+5] == 0x00) {
                int w1 = BitConverter.ToUInt16(rio, i + 6);
                int h1 = BitConverter.ToUInt16(rio, i + 8);
                int w2 = BitConverter.ToUInt16(rio, i + 14);
                int h2 = BitConverter.ToUInt16(rio, i + 16);
                if (w1 == w2 && h1 == h2 && w1 >= 1 && w1 <= 4096 && h1 >= 1 && h1 <= 4096) {
                    byte fl = rio[i + 18];
                    uint dsz = BitConverter.ToUInt32(rio, i + 32);
                    if ((fl == 2 || fl == 3) && dsz > 0 && dsz < 0x10000000) {
                        cr6List.Add(i);
                    }
                }
            }
        }

        // 2. Find all Cr8CT
        var cr8List = new List<Tuple<int, int, int>>();
        for (int i = 0; i <= N - 11; i++) {
            if (rio[i] == 0x00 && rio[i+1] == 0x01 && rio[i+2] == 0x02) {
                int w = BitConverter.ToUInt16(rio, i + 3);
                int h = BitConverter.ToUInt16(rio, i + 5);
                uint sz = BitConverter.ToUInt32(rio, i + 7);
                if (w >= 8 && w <= 4096 && h >= 8 && h <= 4096 && sz == (uint)(w * h) && i + 11 + sz <= N) {
                    cr8List.Add(Tuple.Create(i, w, h));
                }
            }
        }

        Console.WriteLine("[{0}] Found Cr6Ti={1}, Cr8CT={2}", label, cr6List.Count, cr8List.Count);
        var entries = new ConcurrentBag<string>();
        int ok6 = 0, fail6 = 0;

        Parallel.ForEach(cr6List, off => {
            try {
                int W, H; uint fl, dp, dsz;
                byte[] bgra = DecodeCr6Ti(rio, off, out W, out H, out fl, out dp, out dsz);
                if (bgra == null) { System.Threading.Interlocked.Increment(ref fail6); return; }
                string fn = string.Format("cr6ti_{0:X8}_{1}x{2}.png", off, W, H);
                SaveBGRA(bgra, W, H, Path.Combine(outCr6, fn));
                System.Threading.Interlocked.Increment(ref ok6);
                entries.Add(string.Format("  {{\"type\":\"Cr6Ti\",\"offset\":\"0x{0:X8}\",\"width\":{1},\"height\":{2},\"flags\":\"0x{3:X}\",\"depth\":\"0x{4:X}\",\"data_size\":{5},\"file\":\"cr6ti/{6}\"}}", off, W, H, fl, dp, dsz, fn));
            } catch {
                System.Threading.Interlocked.Increment(ref fail6);
            }
        });

        int ok8 = 0;
        Parallel.ForEach(cr8List, t => {
            string fn = string.Format("cr8ct_{0:X8}_{1}x{2}.png", t.Item1, t.Item2, t.Item3);
            SaveGray8(rio, t.Item1 + 11, t.Item2, t.Item3, Path.Combine(outCr8, fn));
            System.Threading.Interlocked.Increment(ref ok8);
            entries.Add(string.Format("  {{\"type\":\"Cr8CT\",\"offset\":\"0x{0:X8}\",\"width\":{1},\"height\":{2},\"file\":\"cr8ct/{3}\"}}", t.Item1, t.Item2, t.Item3, fn));
        });

        var sorted = entries.OrderBy(s => s).ToArray();
        File.WriteAllText(manifestPath, "[\n" + string.Join(",\n", sorted) + "\n]\n", new UTF8Encoding(false));
        Console.WriteLine("[{0}] Exported Cr6Ti={1} (fail={2}), Cr8CT={3} in {4:F1}s", label, ok6, fail6, ok8, sw.Elapsed.TotalSeconds);
    }

    static void Main(string[] args) {
        RunPlatform("PS3", args[0], args[1], args[2], args[3]);
        RunPlatform("XBOX360", args[4], args[5], args[6], args[7]);
    }
}
