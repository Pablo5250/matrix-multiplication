import com.hazelcast.client.HazelcastClient;
import com.hazelcast.core.HazelcastInstance;

import java.io.FileWriter;
import java.io.PrintWriter;
import java.util.Locale;

/**
 * The driver: connects to a running cluster of workers and measures ONE configuration (size n, w workers):
 * warm-up runs (not counted), then measured runs. The script that started the workers stops them after it.
 *
 * Usage: java DistributedBench CLUSTER_NAME N WORKERS WARMUP REPS OUT.csv
 *
 * Timing boundary (end to end): from the moment the driver starts sending B until C is complete in the
 * driver and the map of B is deleted. Starting the workers and creating A and B are not inside it; the
 * time to connect to the cluster is written in its own row (run_type = setup).
 */
public final class DistributedBench {

    private DistributedBench() {
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 6) {
            System.err.println("usage: java DistributedBench CLUSTER_NAME N WORKERS WARMUP REPS OUT.csv");
            System.exit(2);
        }
        String clusterName = args[0];
        int n = Integer.parseInt(args[1]);
        int workers = Integer.parseInt(args[2]);
        int warmup = Integer.parseInt(args[3]);
        int reps = Integer.parseInt(args[4]);

        Cluster.quiet();
        long c0 = System.nanoTime();
        HazelcastInstance client = HazelcastClient.newHazelcastClient(Cluster.clientConfig(clusterName));
        long deadline = System.nanoTime() + 120_000_000_000L;
        while (client.getCluster().getMembers().size() < workers) {
            if (System.nanoTime() > deadline) {
                throw new IllegalStateException("only " + client.getCluster().getMembers().size()
                        + " of " + workers + " workers joined");
            }
            Thread.sleep(20);
        }
        long connectNs = System.nanoTime() - c0;
        if (client.getCluster().getMembers().size() != workers) {
            throw new IllegalStateException("expected " + workers + " workers, found "
                    + client.getCluster().getMembers().size());
        }

        double[][] a = DenseMultiply.random(n, 42L + n);       // same seeds as Assignments 2 and 3
        double[][] b = DenseMultiply.random(n, 4242L + n);

        try (PrintWriter out = new PrintWriter(new FileWriter(args[5]))) {
            out.println("method,n,workers,numeric_type,run_type,rep,time_ns,distribute_b_ns,tasks_ns,cleanup_ns,"
                    + "max_fetch_ns,max_compute_ns,mean_compute_ns,bytes_sent,checksum");
            out.println(String.format(Locale.ROOT, "distributed,%d,%d,double,setup,0,%d,,,,,,,,", n, workers, connectNs));
            double[][] c = null;
            for (int r = 0; r < warmup + reps; r++) {
                c = null;                                     // drop the previous result first
                DistributedMultiply.Phases ph = new DistributedMultiply.Phases();
                long t0 = System.nanoTime();
                c = DistributedMultiply.multiply(client, a, b, DenseMultiply.BLOCK, ph);
                long t1 = System.nanoTime();
                String type = r < warmup ? "warmup" : "measured";
                int rep = r < warmup ? r : r - warmup;
                out.println(String.format(Locale.ROOT, "distributed,%d,%d,double,%s,%d,%d,%d,%d,%d,%d,%d,%d,%d,%s",
                        n, ph.workersUsed, type, rep, t1 - t0, ph.distributeB, ph.tasks, ph.cleanup, ph.maxFetch,
                        ph.maxCompute, ph.meanCompute, ph.bytesSent, DenseMultiply.checksum(c)));
                out.flush();
            }
        }
        client.shutdown();                                   // the script that started the workers stops them
        System.exit(0);
    }
}
