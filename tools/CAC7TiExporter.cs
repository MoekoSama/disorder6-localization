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

class CAC7TiExporter {
    struct BitReader {
        public byte[] Data;
        public int Pos;
        public int End;
        public uint Buf;
        public int Bits;
        public long TotalBitsRead;

        public BitReader(byte[] data, int start, int end) {
            Data = data;
            Pos = start;
            End = end;
            Buf = 0;
            Bits = 0;
            TotalBitsRead = 0;
            Refill();
            Refill();
        }

        void Refill() {
            while (Bits <= 16) {
                uint w = 0;
                if (Pos + 1 < End) {
                    w = (uint)(Data[Pos] | (Data[Pos + 1] << 8));
                    Pos += 2;
                } else if (Pos < End) {
                    w = Data[Pos++];
                } else {
                    Bits += 16;
                    break;
                }
                Buf |= (w << Bits);
                Bits += 16;
            }
        }

        public int ReadBit() {
            int b = (int)(Buf & 1u);
            Buf >>= 1;
            Bits--;
            TotalBitsRead++;
            if (Bits <= 16) Refill();
            return b;
        }

        // Exact equivalent of +0x4000 LUT: 0 -> 0; 1, (d0, c0), (d1, c1)... -> t - 1
        public uint ReadUnsigned() {
            if (ReadBit() == 0) return 0;
            uint t = 1;
            for (int guard = 0; guard < 28; guard++) {
                uint d = (uint)ReadBit();
                t = (t << 1) | d;
                if (ReadBit() == 0) break;
            }
            return t - 1;
        }

        // Exact equivalent of +0x6000 LUT (used in scanline decoder 0x82379270): max 6 pairs, no cont bit after 6th data bit
        public int ReadSignedSmall() {
            if (ReadBit() == 0) return 0;
            int neg = ReadBit();
            int t = 1;
            for (int i = 0; i < 6; i++) {
                if (ReadBit() == 0) break;
                t = (t << 1) | ReadBit();
            }
            return neg != 0 ? -t : t;
        }

        // Exact equivalent of span table ReadSignedUnbounded in 0x82379ec8
        public int ReadSignedUnbounded() {
            if (ReadBit() == 0) return 0;
            int neg = ReadBit();
            int t = 1;
            for (int guard = 0; guard < 28; guard++) {
                if (ReadBit() == 0) break;
                t = (t << 1) | ReadBit();
            }
            return neg != 0 ? -t : t;
        }
    }

    static int Clamp(int v, int lo, int hi) {
        return v < lo ? lo : (v > hi ? hi : v);
    }

    static byte[] DecodeFrame(byte[] rio, int streamOff, int dataSize, int W, int H, int Hcoded, byte bBits, byte gBits, byte rBits, out long bitsRead, out int consumedBytes, out bool wordExact) {
        int end = Math.Min(rio.Length, streamOff + dataSize);
        var br = new BitReader(rio, streamOff, end);

        // 1. Decode horizontal span table for y = 0 .. Hcoded - 1 (exact match to 0x82379ec8 mode 1)
        int[] spanX0 = new int[Hcoded];
        int[] spanLen = new int[Hcoded];
        int curLen = 0;
        int curX0 = 0;
        for (int y = 0; y < Hcoded; y++) {
            curLen += br.ReadSignedUnbounded();
            if (curLen > 0) {
                curX0 += br.ReadSignedUnbounded();
            } else {
                curX0 = 0;
            }
            spanX0[y] = curX0;
            spanLen[y] = curLen > 0 ? curLen : 0;
        }

        // 2. Decode RGBA pixels per scanline (exact match to 0x82379270)
        int shB = 8 - bBits;
        int shG = 16 - gBits;
        int shR = 24 - rBits;
        int maxB = 0xFF >> shB;
        int maxG = 0xFF >> (8 - gBits);
        int maxR = 0xFF >> (8 - rBits);
        uint biasRGB = (uint)(((0xFF >> rBits) << 16) | ((0xFF >> gBits) << 8) | (0xFF >> bBits));

        int outH = Math.Max(H, Hcoded);
        byte[] bgra = new byte[W * outH * 4];
        uint[] sustain = new uint[W + 16];

        int rows = Math.Min(outH, Hcoded);
        for (int y = 0; y < rows; y++) {
            int x = spanX0[y];
            int xEnd = x + spanLen[y];
            if (x < 0) x = 0;
            if (xEnd > W) xEnd = W;

            int a = 0;       // r17
            uint cur = 0;    // r24 (0x00RRGGBB or 0x00BBGGRR)
            int samea = 0;   // r22
            int samef = 0;   // r19
            int f = 1;       // r14
            int dg = 0;      // r25

            while (x < xEnd) {
                if (samea == 0) {
                    a += br.ReadSignedSmall();
                    if (a == 0 || a == 32) {
                        samea = (int)br.ReadUnsigned() + 1;
                    }
                }
                if (a == 0) {
                    int n = samea;
                    for (int i = 0; i < n && x < xEnd; i++) {
                        sustain[x] = 0;
                        x++;
                    }
                    samea = 0;
                    continue;
                }
                if (a == 32) {
                    samea--;
                }
                if (samef == 0) {
                    samef = (int)br.ReadUnsigned() + 1;
                    f ^= 1;
                    dg = 0;
                }
                samef--;

                if (f == 0) {
                    if (br.ReadBit() != 0) {
                        cur = sustain[x];
                        dg = 0;
                    } else {
                        int d1 = br.ReadSignedSmall(); // G delta (r31)
                        int d2 = br.ReadSignedSmall(); // B delta (r6)
                        int d3 = br.ReadSignedSmall(); // R delta (r29)

                        int gCur = (int)(cur & 0x0000FF00u);
                        int gQ = gCur >> shG;
                        int dgClamped = Clamp(dg, -gQ, maxG - gQ);
                        int dgNew = dgClamped + d1;

                        int bCur = (int)(cur & 0x000000FFu);
                        int bQ = bCur >> shB;
                        int dbBase = Clamp(dgNew, -bQ, maxB - bQ);
                        int db = dbBase + d2;

                        int rCur = (int)(cur & 0x00FF0000u);
                        int rQ = rCur >> shR;
                        int drBase = Clamp(dgNew, -rQ, maxR - rQ);
                        int dr = drBase + d3;

                        dg = dgNew;

                        int bNew = bCur + (db << shB);
                        if ((uint)bNew > 0xFFu) bNew = bNew < 0 ? 0 : 0xFF;

                        int gNew = gCur + (dgNew << shG);
                        if ((uint)gNew > 0xFF00u) gNew = gNew < 0 ? 0 : 0xFF00;

                        int rNew = rCur + (dr << shR);
                        if ((uint)rNew > 0xFF0000u) rNew = rNew < 0 ? 0 : 0xFF0000;

                        cur = (uint)(rNew | gNew | bNew);
                    }
                }

                uint rgbOut = cur + biasRGB;
                byte outB = (byte)(rgbOut & 0xFF);
                byte outG = (byte)((rgbOut >> 8) & 0xFF);
                byte outR = (byte)((rgbOut >> 16) & 0xFF);
                byte outA = a >= 32 ? (byte)255 : (byte)Clamp(a * 8, 0, 255);

                int idx = (y * W + x) * 4;
                bgra[idx] = outB;
                bgra[idx + 1] = outG;
                bgra[idx + 2] = outR;
                bgra[idx + 3] = outA;

                sustain[x] = cur;
                x++;
            }
        }

        bitsRead = br.TotalBitsRead;
        consumedBytes = (int)((bitsRead + 7) / 8);
        int wordsBytes = (int)(((bitsRead + 15) / 16) * 2);
        wordExact = (wordsBytes == dataSize);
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

    static void RunPlatform(string label, string rioPath, string outDir, string manifestPath, bool writePngs) {
        var sw = System.Diagnostics.Stopwatch.StartNew();
        Directory.CreateDirectory(outDir);
        byte[] rio = File.ReadAllBytes(rioPath);
        int N = rio.Length;

        var offsets = new List<int>();
        for (int i = 0x1c; i <= N - 0x60; i++) {
            if (rio[i] == 0x00 && rio[i+1] == 0x55 && rio[i+2] == 0x00 && rio[i+3] == 0x7f && rio[i+4] == 0x3f && rio[i+5] == 0x3f) {
                int h = i - 0x1c;
                if (rio[h] == 0x04 && rio[h+1] == 0x01) {
                    offsets.Add(h);
                }
            }
        }

        Console.WriteLine("[{0}] Found CAC7Ti objects={1}", label, offsets.Count);
        var manifest = new ConcurrentBag<string>();
        int okFrames = 0, exactFrames = 0, failFrames = 0;

        Parallel.ForEach(offsets, h => {
            try {
                int W = BitConverter.ToUInt16(rio, h + 4);
                int H = BitConverter.ToUInt16(rio, h + 6);
                int cnt = BitConverter.ToInt32(rio, h + 9);
                uint subLen = BitConverter.ToUInt32(rio, h + 0x42);
                int cur = h + 0x42 + (int)Math.Max(4u, subLen);
                byte b0 = rio[cur];
                byte bBits = rio[cur + 1];
                byte gBits = rio[cur + 2];
                byte rBits = rio[cur + 3];
                cur += 8; // 4B fmt + 4B field_94

                var dszArr = new int[cnt];
                var hCodedArr = new int[cnt];
                for (int k = 0; k < cnt; k++) {
                    // u0 (4), dsz (4), u2 (4), sh0 (4), H_coded (2), sh8 (4)
                    dszArr[k] = BitConverter.ToInt32(rio, cur + 4);
                    hCodedArr[k] = BitConverter.ToUInt16(rio, cur + 16);
                    cur += 22;
                }

                int streamCur = cur;
                for (int k = 0; k < cnt; k++) {
                    int dsz = dszArr[k];
                    int allocSize = (((dsz + 1) >> 1) + 2) << 1; // Exact match to CAC7Ti::Serialize @ 0x8235d618
                    int hc = hCodedArr[k];
                    long bitsRead; int consumed; bool isWordExact;
                    byte[] bgra = DecodeFrame(rio, streamCur, dsz, W, H, hc, bBits, gBits, rBits, out bitsRead, out consumed, out isWordExact);
                    string fn = cnt == 1
                        ? string.Format("cac7ti_{0:X8}_{1}x{2}.png", h, W, H)
                        : string.Format("cac7ti_{0:X8}_f{1}_{2}x{3}_h{4}.png", h, k, W, H, hc);
                    if (writePngs) {
                        SaveBGRA(bgra, W, Math.Max(H, hc), Path.Combine(outDir, fn));
                    }
                    System.Threading.Interlocked.Increment(ref okFrames);
                    if (isWordExact) System.Threading.Interlocked.Increment(ref exactFrames);
                    manifest.Add(string.Format("  {{\"type\":\"CAC7Ti\",\"offset\":\"0x{0:X8}\",\"frame\":{1},\"frames\":{2},\"width\":{3},\"height\":{4},\"h_coded\":{5},\"data_size\":{6},\"alloc_size\":{7},\"bits_read\":{8},\"consumed_bytes\":{9},\"rem_bytes\":{10},\"word16_exact\":{11},\"file\":\"cac7ti/{12}\"}}",
                        h, k, cnt, W, H, hc, dsz, allocSize, bitsRead, consumed, dsz - consumed, isWordExact ? "true" : "false", fn));
                    streamCur += allocSize;
                }
            } catch (Exception ex) {
                System.Threading.Interlocked.Increment(ref failFrames);
                Console.Error.WriteLine("[{0}] FAIL 0x{1:X8}: {2}", label, h, ex.Message);
            }
        });

        var sorted = manifest.OrderBy(s => s).ToArray();
        File.WriteAllText(manifestPath, "[\n" + string.Join(",\n", sorted) + "\n]\n", new UTF8Encoding(false));
        Console.WriteLine("[{0}] Exported CAC7Ti frames={1} (exact={2}, fail={3}) in {4:F1}s", label, okFrames, exactFrames, failFrames, sw.Elapsed.TotalSeconds);
    }

    static void Main(string[] args) {
        bool writePngs = !(args.Length > 6 && args[6] == "--manifest-only");
        RunPlatform("PS3", args[0], args[1], args[2], writePngs);
        RunPlatform("XBOX360", args[3], args[4], args[5], writePngs);
    }
}
