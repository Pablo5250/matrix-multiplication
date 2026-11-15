import com.hazelcast.client.config.ClientConfig;
import com.hazelcast.config.Config;
import com.hazelcast.config.JoinConfig;
import com.hazelcast.config.MapConfig;
import com.hazelcast.config.NetworkConfig;

/**
 * The Hazelcast settings shared by the workers, the driver and the tests.
 *
 * Everything runs on this one computer: every worker is a separate Java process (a Hazelcast member)
 * listening on 127.0.0.1, and they find each other with a fixed list of local ports, never with
 * multicast. No backups are kept, so each number is stored once in the cluster.
 */
public final class Cluster {

    public static final String EXECUTOR = "matmul";
    public static final int FIRST_PORT = 5701;
    public static final int PORTS = 40;
    public static final int CLIENT_PORTS = 4;

    private Cluster() {
    }

    /** Call before creating any Hazelcast instance: no usage statistics are sent to Hazelcast. */
    public static void quiet() {
        System.setProperty("hazelcast.phone.home.enabled", "false");
        System.setProperty("hazelcast.logging.type", "jdk");
        java.util.logging.Logger.getLogger("com.hazelcast").setLevel(java.util.logging.Level.WARNING);
    }

    public static Config memberConfig(String clusterName) {
        Config config = new Config();
        config.setClusterName(clusterName);
        config.setProperty("hazelcast.phone.home.enabled", "false");

        NetworkConfig net = config.getNetworkConfig();
        net.setPort(FIRST_PORT).setPortAutoIncrement(true).setPortCount(PORTS);
        net.getInterfaces().setEnabled(true).addInterface("127.0.0.1");
        JoinConfig join = net.getJoin();
        join.getMulticastConfig().setEnabled(false);
        join.getAutoDetectionConfig().setEnabled(false);
        join.getTcpIpConfig().setEnabled(true);
        for (int p = FIRST_PORT; p < FIRST_PORT + PORTS; p++) {
            join.getTcpIpConfig().addMember("127.0.0.1:" + p);
        }

        // One thread per worker does the multiplication, so w workers compare with w threads of Assignment 3
        config.getExecutorConfig(EXECUTOR).setPoolSize(1);
        config.addMapConfig(new MapConfig("B-*").setBackupCount(0).setAsyncBackupCount(0));
        return config;
    }

    public static ClientConfig clientConfig(String clusterName) {
        ClientConfig config = new ClientConfig();
        config.setClusterName(clusterName);
        config.setProperty("hazelcast.phone.home.enabled", "false");
        for (int p = FIRST_PORT; p < FIRST_PORT + CLIENT_PORTS; p++) {   // one worker is enough to find all the others
            config.getNetworkConfig().addAddress("127.0.0.1:" + p);
        }
        return config;
    }
}
