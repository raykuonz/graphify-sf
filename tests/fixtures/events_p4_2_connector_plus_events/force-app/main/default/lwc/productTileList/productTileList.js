import { LightningElement } from 'lwc';
import PRODUCTS_FILTERED_MESSAGE from '@salesforce/messageChannel/ProductsFiltered__c';

export default class ProductTileList extends LightningElement {
    channel = PRODUCTS_FILTERED_MESSAGE;
}
