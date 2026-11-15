import com.hazelcast.nio.ObjectDataInput;
import com.hazelcast.nio.ObjectDataOutput;
import com.hazelcast.nio.serialization.DataSerializable;

import java.io.IOException;

/** What a worker sends back: its band of C and how long it spent getting B and multiplying. */
public final class BandResult implements DataSerializable {

    Band c;
    long fetchNs;
    long computeNs;
    String worker;

    public BandResult() {                                    // needed by Hazelcast to read it back
    }

    public BandResult(Band c, long fetchNs, long computeNs, String worker) {
        this.c = c;
        this.fetchNs = fetchNs;
        this.computeNs = computeNs;
        this.worker = worker;
    }

    @Override
    public void writeData(ObjectDataOutput out) throws IOException {
        c.writeData(out);
        out.writeLong(fetchNs);
        out.writeLong(computeNs);
        out.writeString(worker);
    }

    @Override
    public void readData(ObjectDataInput in) throws IOException {
        c = new Band();
        c.readData(in);
        fetchNs = in.readLong();
        computeNs = in.readLong();
        worker = in.readString();
    }
}
