import java.util.*;

public class RunTemporal {
    static ArrayList<Integer> items(String value) {
        ArrayList<Integer> result = new ArrayList<Integer>();
        if (!value.equals("-")) {
            for (String token : value.split(",")) result.add(Integer.valueOf(token));
        }
        Collections.sort(result);
        return result;
    }

    static int[] horizons(String value) {
        String[] tokens = value.split(",");
        int[] result = new int[tokens.length];
        for (int i = 0; i < tokens.length; i++) result[i] = Integer.parseInt(tokens[i]);
        return result;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 9 && args.length != 11) {
            throw new IllegalArgumentException(
                "RunTemporal version input output minsup minconf X Y endSeconds horizons " +
                "[constraintHorizon minTemporalConfidence]"
            );
        }
        TaSRM_V3 miner = new TaSRM_V3();
        miner.version = Integer.parseInt(args[0]);
        miner.configureTemporalProfile(Integer.parseInt(args[7]), horizons(args[8]));
        if (args.length == 11) {
            miner.setTemporalConfidenceConstraint(Integer.parseInt(args[9]), Double.parseDouble(args[10]));
        }
        miner.runAlgorithm(
            args[1], args[2], Integer.parseInt(args[3]), Double.parseDouble(args[4]),
            items(args[5]), items(args[6])
        );
        miner.printStats();
    }
}
