public with sharing class FeatureFlagReader {
    public static Map<String, Feature_Flag__mdt> loadAllFlags() {
        // Ghost_Flag__mdt.getAll();
        String note = 'Quoted_Flag__mdt.getAll()';
        return Feature_Flag__mdt.getAll();
    }

    public static List<String> unrelatedGetAll() {
        return RegularHelper.getAll();
    }
}
