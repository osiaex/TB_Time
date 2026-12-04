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
        if (args.length != 9 && args.length != 10 && args.length != 11 && args.length != 17) {
            throw new IllegalArgumentException(
                "RunTemporal version input output minsup minconf X Y endSeconds horizons " +
                "[fixed] OR [constraintHorizon minTemporalConfidence] OR " +
                "[pareto minLead horizon minHits minDenominator epsCoverage epsConfidence epsLeadHours]"
            );
        }
        TaSRM_V3 miner = new TaSRM_V3();
        miner.version = Integer.parseInt(args[0]);
        miner.configureTemporalProfile(Integer.parseInt(args[7]), horizons(args[8]));
        if (args.length == 11) {
            miner.setTemporalConfidenceConstraint(Integer.parseInt(args[9]), Double.parseDouble(args[10]));
        }
        ArrayList<Integer> left = items(args[5]);
        ArrayList<Integer> right = items(args[6]);
        if (args.length == 10) {
            if (!args[9].equals("fixed")) throw new IllegalArgumentException("Expected fixed mode");
            if (right.isEmpty()) throw new IllegalArgumentException("Fixed mode requires a consequent query");
            miner.setMaxConsequentSize(right.size());
        }
        if (args.length == 17) {
            if (!args[9].equals("pareto")) throw new IllegalArgumentException("Expected pareto mode");
            miner.configureActionablePareto(
                Integer.parseInt(args[10]), Integer.parseInt(args[11]),
                Integer.parseInt(args[12]), Integer.parseInt(args[13]),
                Double.parseDouble(args[14]), Double.parseDouble(args[15]),
                Double.parseDouble(args[16])
            );
            miner.setMaxConsequentSize(right.size());
        }
        miner.runAlgorithm(
            args[1], args[2], Integer.parseInt(args[3]), Double.parseDouble(args[4]),
            left, right
        );
        miner.printStats();
    }
}
