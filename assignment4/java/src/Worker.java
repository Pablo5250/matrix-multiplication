import com.hazelcast.core.Hazelcast;
import com.hazelcast.core.HazelcastInstance;

/**
 * One worker: a Hazelcast member in its own Java process. It stores its part of the distributed map
 * and runs the tasks it receives. It runs until the benchmark script stops its process.
 *
 * Usage: java Worker CLUSTER_NAME
 */
public final class Worker {

    private Worker() {
    }

    public static void main(String[] args) {
        if (args.length != 1) {
            System.err.println("usage: java Worker CLUSTER_NAME");
            System.exit(2);
        }
        Cluster.quiet();
        HazelcastInstance hz = Hazelcast.newHazelcastInstance(Cluster.memberConfig(args[0]));
        System.out.println("WORKER READY " + hz.getCluster().getLocalMember().getAddress());
        System.out.flush();
    }
}
