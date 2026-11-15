import com.hazelcast.core.HazelcastInstance;
import com.hazelcast.core.HazelcastInstanceAware;
import com.hazelcast.map.IMap;
import com.hazelcast.nio.ObjectDataInput;
import com.hazelcast.nio.ObjectDataOutput;
import com.hazelcast.nio.serialization.DataSerializable;

import java.io.IOException;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.Callable;

/**
 * The job of one worker: multiply its band of rows of A by the whole B.
 *
 * The band of A travels inside the task. B is read from the distributed map, where it is stored in
 * bands of rows spread over all the workers, so most of it comes from the other workers.
 */
public final class BandTask implements Callable<BandResult>, DataSerializable, HazelcastInstanceAware {

    private String bMapName;
    private int n;
    private int size;
    private Band a;
    private transient HazelcastInstance hz;

    public BandTask() {                                      // needed by Hazelcast to read it back
    }

    public BandTask(String bMapName, int n, int size, Band a) {
        this.bMapName = bMapName;
        this.n = n;
        this.size = size;
        this.a = a;
    }

    @Override
    public void setHazelcastInstance(HazelcastInstance hz) {
        this.hz = hz;
    }

    @Override
    public BandResult call() {
        long t0 = System.nanoTime();
        IMap<Integer, Band> bMap = hz.getMap(bMapName);
        Set<Integer> keys = new HashSet<>();
        for (int k = 0; k * size < n; k++) {
            keys.add(k);
        }
        double[][] b = new double[n][];
        for (Map.Entry<Integer, Band> e : bMap.getAll(keys).entrySet()) {
            Band band = e.getValue();
            System.arraycopy(band.rows, 0, b, band.rowStart, band.rows.length);
        }
        long t1 = System.nanoTime();

        double[][] c = new double[a.rows.length][n];
        DenseMultiply.blockedRows(a.rows, b, c, 0, a.rows.length, size);
        long t2 = System.nanoTime();
        return new BandResult(new Band(a.rowStart, c), t1 - t0, t2 - t1, hz.getName());
    }

    @Override
    public void writeData(ObjectDataOutput out) throws IOException {
        out.writeString(bMapName);
        out.writeInt(n);
        out.writeInt(size);
        a.writeData(out);
    }

    @Override
    public void readData(ObjectDataInput in) throws IOException {
        bMapName = in.readString();
        n = in.readInt();
        size = in.readInt();
        a = new Band();
        a.readData(in);
    }
}
