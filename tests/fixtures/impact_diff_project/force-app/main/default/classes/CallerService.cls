public with sharing class CallerService {
    public static String run() {
        return TargetService.compute();
    }
}
