import java.util.Random;

/**
 * Sequential dense matrix multiplication, reused from Assignment 3 (blocked method of Assignment 2).
 *
 * The sequential, parallel and distributed versions all run blockedRows, so they run exactly the same
 * code. Each c[i][j] adds its terms in the same order (k = 0, 1, ..., n-1), so all the versions give
 * exactly the same result. Only change from Assignment 3: tileRow takes n from B, so a worker can call
 * blockedRows with only its band of rows of A and C.
 */
public final class DenseMultiply {

    /** Tile size: 64 x 64 doubles = 32 KB, the size of the L1 cache. */
    public static final int BLOCK = 64;

    private DenseMultiply() {
    }

    /** Basic loop order i-j-k from Assignment 1. Used only as the reference in the tests. */
    public static double[][] ijk(double[][] a, double[][] b) {
        int n = a.length;
        double[][] c = new double[n][n];
        for (int i = 0; i < n; i++) {
            for (int j = 0; j < n; j++) {
                for (int k = 0; k < n; k++) {
                    c[i][j] += a[i][k] * b[k][j];
                }
            }
        }
        return c;
    }

    /** Sequential baseline: the blocked method of Assignment 2, with no threads. */
    public static double[][] blocked(double[][] a, double[][] b, int size) {
        int n = a.length;
        double[][] c = new double[n][n];
        blockedRows(a, b, c, 0, n, size);
        return c;
    }

    /** Blocked i-k-j work for the rows rowStart (included) to rowEnd (not included) of C. */
    public static void blockedRows(double[][] a, double[][] b, double[][] c, int rowStart, int rowEnd, int size) {
        for (int ii = rowStart; ii < rowEnd; ii += size) {
            tileRow(a, b, c, ii, Math.min(ii + size, rowEnd), size);
        }
    }

    /**
     * One band of at most size rows of C. It is a separate method on purpose: it is called many times in
     * every multiplication, so the JIT compiles it fully after a few calls. When the whole multiplication was
     * one long call, the sequential version sometimes stayed in slower code for all the runs.
     */
    private static void tileRow(double[][] a, double[][] b, double[][] c, int ii, int iMax, int size) {
        int n = b.length;                                   // k runs over all of B, also when a and c are one band of rows
        for (int kk = 0; kk < n; kk += size) {
            int kMax = Math.min(kk + size, n);
            for (int jj = 0; jj < n; jj += size) {
                int jMax = Math.min(jj + size, n);
                for (int i = ii; i < iMax; i++) {
                    double[] ci = c[i];
                    double[] ai = a[i];
                    for (int k = kk; k < kMax; k++) {
                        double aik = ai[k];
                        double[] bk = b[k];
                        for (int j = jj; j < jMax; j++) {
                            ci[j] += aik * bk[j];
                        }
                    }
                }
            }
        }
    }

    /** n x n matrix of random numbers in [0, 1) with a fixed seed. */
    public static double[][] random(int n, long seed) {
        Random rnd = new Random(seed);
        double[][] m = new double[n][n];
        for (int i = 0; i < n; i++) {
            for (int j = 0; j < n; j++) {
                m[i][j] = rnd.nextDouble();
            }
        }
        return m;
    }

    /** Sum of all elements, row by row (used to check and to consume the result). */
    public static double checksum(double[][] c) {
        double s = 0.0;
        for (double[] row : c) {
            for (double x : row) {
                s += x;
            }
        }
        return s;
    }
}
