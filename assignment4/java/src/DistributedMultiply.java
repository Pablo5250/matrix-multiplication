import com.hazelcast.cluster.Member;
import com.hazelcast.core.HazelcastInstance;
import com.hazelcast.core.IExecutorService;
import com.hazelcast.map.IMap;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Future;

/**
 * Distributed multiplication C = A x B with Hazelcast, run by the driver (a Hazelcast client).
 *
 * 1. Partitioning: B is cut into bands of 64 rows and stored in a distributed map, so each worker keeps a
 *    part of it. A and C are cut into w bands of rows, one per worker (w = number of workers).
 * 2. Placement: band i of A is sent inside a task to worker i. The worker reads all of B from the map,
 *    multiplies with the same blocked code as Assignment 3 and returns its band of C.
 * 3. Collection: the driver puts the bands of C together and deletes the map of B.
 */
public final class DistributedMultiply {

    /** Bands of B per putAll call, so no single message gets too big. */
    private static final int PUT_BATCH = 16;

    private DistributedMultiply() {
    }

    /** Times of the parts of one multiplication (nanoseconds). The worker times overlap each other. */
    public static final class Phases {
        long distributeB;      // driver puts B into the distributed map
        long tasks;            // from sending the tasks until the last band of C arrives
        long cleanup;          // deleting the map of B
        long maxFetch;         // slowest worker: reading B from the map
        long maxCompute;       // slowest worker: multiplying
        long meanCompute;
        long bytesSent;        // numbers sent between processes (an estimate from the sizes, see below)
        int workersUsed;
    }

    public static double[][] multiply(HazelcastInstance client, double[][] a, double[][] b, int size, Phases ph)
            throws InterruptedException, ExecutionException {
        int n = a.length;
        List<Member> members = new ArrayList<>(client.getCluster().getMembers());
        members.sort(Comparator.comparing(m -> m.getUuid().toString()));
        int w = Math.min(members.size(), n);

        long t0 = System.nanoTime();
        String bName = "B-" + UUID.randomUUID();
        IMap<Integer, Band> bMap = client.getMap(bName);
        Map<Integer, Band> batch = new HashMap<>();
        for (int k = 0; k * size < n; k++) {
            int start = k * size;
            batch.put(k, new Band(start, Arrays.copyOfRange(b, start, Math.min(start + size, n))));
            if (batch.size() == PUT_BATCH) {
                bMap.putAll(batch);
                batch.clear();
            }
        }
        if (!batch.isEmpty()) {
            bMap.putAll(batch);
        }
        long t1 = System.nanoTime();

        IExecutorService executor = client.getExecutorService(Cluster.EXECUTOR);
        List<Future<BandResult>> futures = new ArrayList<>();
        for (int i = 0; i < w; i++) {
            int start = ParallelMultiply.chunkStart(i, n, w);
            int end = ParallelMultiply.chunkStart(i + 1, n, w);
            Band aBand = new Band(start, Arrays.copyOfRange(a, start, end));
            futures.add(executor.submitToMember(new BandTask(bName, n, size, aBand), members.get(i)));
        }
        double[][] c = new double[n][];
        long sumCompute = 0;
        ph.maxFetch = 0;
        ph.maxCompute = 0;
        for (Future<BandResult> f : futures) {
            BandResult r = f.get();
            System.arraycopy(r.c.rows, 0, c, r.c.rowStart, r.c.rows.length);
            ph.maxFetch = Math.max(ph.maxFetch, r.fetchNs);
            ph.maxCompute = Math.max(ph.maxCompute, r.computeNs);
            sumCompute += r.computeNs;
        }
        long t2 = System.nanoTime();
        bMap.destroy();
        long t3 = System.nanoTime();

        long matrixBytes = 8L * n * n;
        ph.distributeB = t1 - t0;
        ph.tasks = t2 - t1;
        ph.cleanup = t3 - t2;
        ph.meanCompute = sumCompute / w;
        ph.workersUsed = w;
        // B goes once from the driver into the map, each worker then reads the (w - 1) / w of B that the other
        // workers keep, and A and C go once each way: (1 + (w - 1) + 1 + 1) matrices of 8 n^2 bytes
        ph.bytesSent = matrixBytes * (w + 2);
        return c;
    }
}
