import com.hazelcast.client.HazelcastClient;
import com.hazelcast.core.DistributedObject;
import com.hazelcast.core.Hazelcast;
import com.hazelcast.core.HazelcastInstance;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Correctness tests. Part 1 checks the multiplication code on one computer. Part 2 starts real Hazelcast
 * workers (here inside this test process) and checks that the distributed result is exactly the same.
 */
public final class Tests {

    private static int failures = 0;

    private Tests() {
    }

    private static void check(String name, boolean ok) {
        System.out.println((ok ? "PASS  " : "FAIL  ") + name);
        if (!ok) {
            failures++;
        }
    }

    private static boolean same(double[][] x, double[][] y) {
        return Arrays.deepEquals(x, y);                      // exact comparison, no tolerance
    }

    private static double[][] identity(int n) {
        double[][] m = new double[n][n];
        for (int i = 0; i < n; i++) {
            m[i][i] = 1.0;
        }
        return m;
    }

    public static void main(String[] args) throws Exception {
        int block = DenseMultiply.BLOCK;
        double[][] a2 = {{1, 2}, {3, 4}}, b2 = {{5, 6}, {7, 8}}, e2 = {{19, 22}, {43, 50}};
        double[][] a3 = {{1, 2, 3}, {4, 5, 6}, {7, 8, 9}}, b3 = {{9, 8, 7}, {6, 5, 4}, {3, 2, 1}};
        double[][] e3 = {{30, 24, 18}, {84, 69, 54}, {138, 114, 90}};

        // ---- Part 1: one computer
        check("ijk: known 2x2", same(DenseMultiply.ijk(a2, b2), e2));
        check("sequential: known 3x3", same(DenseMultiply.blocked(a3, b3, block), e3));
        for (int n : new int[]{100, 257}) {
            double[][] a = DenseMultiply.random(n, 1000L + n);
            double[][] b = DenseMultiply.random(n, 2000L + n);
            double[][] base = DenseMultiply.ijk(a, b);
            check("sequential = ijk exactly (n=" + n + ")", same(DenseMultiply.blocked(a, b, block), base));
            for (int p : new int[]{1, 4, 12}) {
                check("parallel p=" + p + " = ijk exactly (n=" + n + ")", same(ParallelMultiply.blocked(a, b, block, p), base));
            }
            // a worker multiplies only its band of rows of A: the rows must equal the same rows of the full C
            int start = 37, end = 91;
            double[][] cBand = new double[end - start][n];
            DenseMultiply.blockedRows(Arrays.copyOfRange(a, start, end), b, cBand, 0, end - start, block);
            check("one band of rows = the same rows of C (n=" + n + ")", same(cBand, Arrays.copyOfRange(base, start, end)));
        }

        // ---- Part 2: real Hazelcast workers, added one by one
        Cluster.quiet();
        String name = "tests-" + ProcessHandle.current().pid();
        List<HazelcastInstance> workers = new ArrayList<>();
        HazelcastInstance client = null;
        try {
            for (int w = 1; w <= 3; w++) {
                workers.add(Hazelcast.newHazelcastInstance(Cluster.memberConfig(name)));
                if (client == null) {
                    client = HazelcastClient.newHazelcastClient(Cluster.clientConfig(name));
                }
                while (client.getCluster().getMembers().size() < w) {
                    Thread.sleep(50);
                }
                String tag = " (" + w + " worker" + (w > 1 ? "s" : "") + ")";
                DistributedMultiply.Phases ph = new DistributedMultiply.Phases();
                check("distributed: known 2x2" + tag, same(DistributedMultiply.multiply(client, a2, b2, block, ph), e2));
                check("distributed: known 3x3" + tag, same(DistributedMultiply.multiply(client, a3, b3, block, ph), e3));
                check("distributed: 1x1" + tag, same(DistributedMultiply.multiply(client,
                        new double[][]{{3}}, new double[][]{{4}}, block, ph), new double[][]{{12}}));
                check("distributed: uses min(workers, n) workers" + tag, ph.workersUsed == 1);
                for (int n : new int[]{70, 130}) {
                    double[][] r = DenseMultiply.random(n, n);
                    check("distributed: A x I = A (n=" + n + ")" + tag, same(DistributedMultiply.multiply(client, r, identity(n), block, ph), r));
                    check("distributed: A x 0 = 0 (n=" + n + ")" + tag, same(DistributedMultiply.multiply(client, r, new double[n][n], block, ph), new double[n][n]));
                }
                for (int n : new int[]{100, 257}) {
                    double[][] a = DenseMultiply.random(n, 1000L + n);
                    double[][] b = DenseMultiply.random(n, 2000L + n);
                    check("distributed = ijk exactly (n=" + n + ")" + tag,
                            same(DistributedMultiply.multiply(client, a, b, block, ph), DenseMultiply.ijk(a, b)));
                }
                check("distributed: every worker got a task" + tag, ph.workersUsed == w);
                // bands of 8 rows: B has 33 bands, more than one batch of reads (BandTask.FETCH_BATCH)
                double[][] a8 = DenseMultiply.random(257, 3001);
                double[][] b8 = DenseMultiply.random(257, 3002);
                check("distributed = ijk with B read in several batches (n=257, bands of 8)" + tag,
                        (257 + 7) / 8 > BandTask.FETCH_BATCH
                        && same(DistributedMultiply.multiply(client, a8, b8, 8, ph), DenseMultiply.ijk(a8, b8)));
            }

            // Repeats: the result must never change from one run to another
            double[][] a = DenseMultiply.random(150, 11);
            double[][] b = DenseMultiply.random(150, 22);
            double[][] base = DenseMultiply.blocked(a, b, block);
            boolean allSame = true;
            for (int r = 0; r < 30; r++) {
                allSame &= same(DistributedMultiply.multiply(client, a, b, block, new DistributedMultiply.Phases()), base);
            }
            check("distributed (3 workers): same result in 30 repeats", allSame);

            boolean noLeftovers = true;
            for (DistributedObject o : client.getDistributedObjects()) {
                noLeftovers &= !o.getName().startsWith("B-");
            }
            check("the map of B is deleted after each multiplication", noLeftovers);
        } finally {
            if (client != null) {
                client.shutdown();
            }
            for (HazelcastInstance hz : workers) {
                hz.shutdown();
            }
        }

        System.out.println(failures == 0 ? "All tests passed" : failures + " tests FAILED");
        System.exit(failures == 0 ? 0 : 1);
    }
}
