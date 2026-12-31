public with sharing class UsedClass {
    public static void doWork() {
        List<Contact> contacts = [SELECT Id FROM Contact LIMIT 1];
    }
}
