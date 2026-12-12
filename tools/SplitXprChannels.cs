using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;

class SplitXprChannels {
    static void Main(string[] args) {
        string src = args[0], outDir = args[1];
        using (var bmp = new Bitmap(src)) {
            int W = bmp.Width, H = bmp.Height;
            string[] names = { "Arial_16_chR.png", "Arial_16_chG.png", "Arial_16_chB.png", "Arial_16_chA.png" };
            for (int c = 0; c < 4; c++) {
                using (var dst = new Bitmap(W, H, PixelFormat.Format32bppArgb)) {
                    for (int y = 0; y < H; y++) {
                        for (int x = 0; x < W; x++) {
                            Color p = bmp.GetPixel(x, y);
                            int v = c == 0 ? p.R : c == 1 ? p.G : c == 2 ? p.B : p.A;
                            dst.SetPixel(x, y, Color.FromArgb(255, v, v, v));
                        }
                    }
                    dst.Save(Path.Combine(outDir, names[c]), ImageFormat.Png);
                }
            }
            Console.WriteLine("Split 4 channels OK: " + W + "x" + H);
        }
    }
}
