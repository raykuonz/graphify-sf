public with sharing class AccountStatusUpdater {
    public static Schema.SObjectField statusFieldToken() {
        return Account.Status__c;
    }

    public static void promote(Account acc) {
        acc.Tier__c = 'Gold';
        acc.Name = 'Acme Corp';
        String ignored = unknownVar.Secret__c;
        String rel = acc.Parent__r.Legacy__c;
        // acc.Commented__c = 'Nope';
        String literal = 'Account.InString__c';
        List<Account> rows = [SELECT Id, Parent.Region__c FROM Account WHERE Tier__c = :acc.Tier__c];
    }
}
