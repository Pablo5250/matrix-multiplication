import com.hazelcast.nio.ObjectDataInput;
import com.hazelcast.nio.ObjectDataOutput;
import com.hazelcast.nio.serialization.DataSerializable;

import java.io.IOException;

/** A band of consecutive rows of a matrix, as it travels between the processes. */
public final class Band implements DataSerializable {

    int rowStart;
    double[][] rows;

    public Band() {                                          // needed by Hazelcast to read it back
    }

    public Band(int rowStart, double[][] rows) {
        this.rowStart = rowStart;
        this.rows = rows;
    }

    /** Bytes of the numbers only (8 per double), without the small headers. */
    public long dataBytes() {
        long count = 0;
        for (double[] row : rows) {
            count += row.length;
        }
        return 8 * count;
    }

    @Override
    public void writeData(ObjectDataOutput out) throws IOException {
        out.writeInt(rowStart);
        out.writeInt(rows.length);
        for (double[] row : rows) {
            out.writeDoubleArray(row);
        }
    }

    @Override
    public void readData(ObjectDataInput in) throws IOException {
        rowStart = in.readInt();
        rows = new double[in.readInt()][];
        for (int i = 0; i < rows.length; i++) {
            rows[i] = in.readDoubleArray();
        }
    }
}
