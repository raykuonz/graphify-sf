trigger AccountTrigger on Account (after insert) {
    UsedClass.doWork();
}
