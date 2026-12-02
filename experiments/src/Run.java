import java.util.*;
public class Run {
    static ArrayList<Integer> items(String s) {
        ArrayList<Integer> a = new ArrayList<>();
        if (!s.equals("-")) for (String token : s.split(",")) a.add(Integer.valueOf(token));
        Collections.sort(a);
        return a;
    }
    public static void main(String[] args) throws Exception {
        TaSRM_V3 miner = new TaSRM_V3();
        miner.version = Integer.parseInt(args[0]);
        miner.runAlgorithm(args[1],args[2],Integer.parseInt(args[3]),0.5,items(args[4]),items(args[5]));
        miner.printStats();
    }
}
