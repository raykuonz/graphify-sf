import { LightningElement } from 'lwc';
import ABSENT_CHANNEL from '@salesforce/messageChannel/AbsentChannel__c';

export default class MissingChanLwc extends LightningElement {
    channel = ABSENT_CHANNEL;
}
