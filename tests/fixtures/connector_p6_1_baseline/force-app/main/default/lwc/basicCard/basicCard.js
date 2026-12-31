import { LightningElement } from 'lwc';
import ACCOUNT_OBJECT from '@salesforce/schema/Account';

export default class BasicCard extends LightningElement {
    objectApiName = ACCOUNT_OBJECT;
}
