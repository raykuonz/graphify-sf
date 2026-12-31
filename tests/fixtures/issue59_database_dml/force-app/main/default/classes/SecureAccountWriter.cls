public with sharing class SecureAccountWriter {
    public static void persistAll(
        Account acc,
        List<Account> accs,
        List<Opportunity> opps,
        List<Case> cases,
        Account dupAcc,
        List<Lead> leads
    ) {
        Database.insert(acc, AccessLevel.USER_MODE);
        Database.update(accs, false, AccessLevel.USER_MODE);
        Database.upsert(opps, false);
        Database.delete(cases, true);
        Database.merge(acc, dupAcc);
        Database.undelete(leads, false);
    }

    public static void unresolvableCalls(Id recordId) {
        Database.insert(fetchDynamicRecords(), AccessLevel.USER_MODE);
        Database.update(Helper.buildList(), false);
        Database.delete(recordId, false);
        Database.delete('001000000000001AAA');
        Database.insert(new Account(Name = 'Inline'), AccessLevel.USER_MODE);
        Database.update(undeclaredVar, AccessLevel.USER_MODE);
    }

    private static List<SObject> fetchDynamicRecords() {
        return new List<SObject>();
    }
}
