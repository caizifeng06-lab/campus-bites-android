import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import javax.imageio.ImageIO;

/** Host-only JDK probe. Reads two PNGs on stdin, never writes the frames. */
public final class FrameCheck {
    static BufferedImage read(DataInputStream in) throws Exception {
        int size = in.readInt();
        if (size < 1 || size > 32*1024*1024) throw new IllegalArgumentException("frame size");
        byte[] data = new byte[size];
        in.readFully(data);
        BufferedImage b = ImageIO.read(new ByteArrayInputStream(data));
        if (b == null) throw new IllegalArgumentException("frame format");
        return b;
    }
    static int light(int rgb) {
        int r = (rgb >> 16) & 255, g = (rgb >> 8) & 255, b = rgb & 255;
        return (3*r+6*g+b)/10;
    }
    static boolean stable(BufferedImage a, BufferedImage b, int x, int y, int endX, int endY) {
        if (x<0 || y<0 || endX>a.getWidth() || endY>a.getHeight()
                || endX-x<8 || endY-y<8) return false;
        int count = (endX-x)*(endY-y), dark = 0, paper = 0, changed = 0;
        for (int j=y; j<endY; j++) {
            for (int i=x; i<endX; i++) {
                int one = light(a.getRGB(i,j)), two = light(b.getRGB(i,j));
                if (one<150 && two<150) dark++;
                if (one>205 && two>205) paper++;
                if (Math.abs(one-two)>24) changed++;
            }
        }
        return dark>=Math.max(12,count/150) && paper>count/5 && changed<=count/100;
    }
    public static void main(String[] args) throws Exception {
        DataInputStream in = new DataInputStream(System.in);
        BufferedImage first = read(in), second = read(in);
        boolean ok = first.getWidth()==second.getWidth() && first.getHeight()==second.getHeight()
                && args.length>=8 && args.length%4==0;
        for (int i=0; ok && i<args.length; i+=4)
            ok = stable(first,second,Integer.parseInt(args[i]),Integer.parseInt(args[i+1]),
                    Integer.parseInt(args[i+2]),Integer.parseInt(args[i+3]));
        System.out.print(ok?"ready":"wait");
    }
}
