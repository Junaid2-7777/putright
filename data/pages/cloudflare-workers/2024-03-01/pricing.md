---
pcx_content_type: concept
title: Pricing
weight: 1
meta:
  description: Workers plans and pricing information.
---

# Pricing

{{<Aside type="warning">}}

All users on the Workers Paid plan have been **automatically migrated** from the Bundled and Unbound usage models to the [Standard usage model](https://blog.cloudflare.com/workers-pricing-scale-to-zero/) on March 1, 2024. 

- To learn what this migration means for Workers pricing, refer to [Pricing](/workers/platform/pricing/). 
- To learn about how this migration impacts Worker limits, refer to [Limits](/workers/platform/limits/). 


{{</Aside>}}

By default, users have access to the Workers Free plan. The Workers Free plan includes limited usage of Workers, Pages Functions and Workers KV. Read more about the [Free plan limits](/workers/platform/limits/#worker-limits).

The Workers Paid plan includes Workers, Pages Functions, Workers KV, and Durable Objects usage for a minimum charge of $5 USD per month for an account. The plan includes increased initial usage allotments, with clear charges for usage that exceeds the base plan.

All included usage is on a monthly basis.

{{<Aside type="note" header="Pages Functions billing">}}
  
All [Pages Functions](/pages/functions/) are billed as Workers. All pricing and inclusions in this document apply to Pages Functions. Refer to [Functions Pricing](/pages/functions/pricing/) for more information on Pages Functions pricing.

{{</Aside>}}

## Workers

Usage models are settings on your Workers that specify how you are billed for usage, as well as the upper [limits](/workers/platform/limits/#worker-limits) for how many milliseconds of {{<glossary-tooltip term_id="CPU time" link="/workers/glossary/?term=cpu+time">}}CPU time{{</glossary-tooltip>}} your Worker can use per invocation. 

Users on the Workers Paid plan only have access to the Standard usage model. 

Workers Enterprise accounts are billed based on the usage model specified in their contract. To switch to the Standard usage model, reach out to your CSM. Some Workers Enterprise customers maintain the ability to change usage models. 


{{<table-wrap>}}
|             |  Requests<sup>1</sup>                                                                                                | Duration                | CPU time                                                   |
| ----------- | -------------------------------------------------------------------------------------------------------------------- | ----------------------- | ---------------------------------------------------------- |
| **Free**    |  100,000 per day                                                    | No charge for duration                                                                    | 10 milliseconds of CPU time per invocation                 |
| **Standard** |  10 million included per month <br /> +$0.30 per additional million | No charge or limit for duration  | 30 million CPU milliseconds included per month<br /> +$0.02 per additional million CPU milliseconds<br /><br/> Max of 30 seconds of CPU time per invocation <br /> Max of 15 minutes of CPU time per [Cron Trigger](/workers/configuration/cron-triggers/) or [Queue Consumer](/queues/reference/javascript-apis/#consumer) invocation                    |

{{</table-wrap>}}
<sup>1</sup>  Inbound requests to your Worker. Cloudflare does not bill for [subrequests](/workers/platform/limits/#subrequests) you make from your Worker.

### Example pricing: Standard Usage Model

A Worker that serves 100 million requests per month, and uses an average of 7 milliseconds (ms) of CPU time per request, would have the following estimated costs:

{{<table-wrap>}}

|                    |  Monthly Costs      |  Formula                                                                                                 |
| ------------------ | ------------------- | -------------------------------------------------------------------------------------------------------- |
| **Subscription**   |  $5.00              |                                                                                                          |
| **Requests**       |  $27.00             | (100,000,000 requests - 10,000,000 included requests) / 1,000,000 * $0.30                                |
| **CPU time**       |  $13.40             | (7 ms of CPU time per request * 100,000,000 requests - 30,000,000 included CPU ms) / 1,000,000 * $0.02  |
| **Total**          |  $45.40             |                                                                                                          |

{{</table-wrap>}}

{{<Aside type="note" header="Custom limits">}}

To prevent accidental runaway bills or denial-of-wallet attacks, configure the maximum amount of CPU time that can be used per invocation by [defining limits in your Worker's `wrangler.toml` file](/workers/wrangler/configuration/#limits), or via the Cloudflare dashboard (Workers & Pages > Select your Worker > Settings > CPU Limits).

If you had a Worker on the Bundled usage model prior to the migration to Standard pricing on March 1, 2024, Cloudflare has automatically added a 50 ms CPU limit on your Worker. 

{{</Aside>}}

### Deprecated usage models

{{<table-wrap>}}

|             |  Requests<sup>1</sup>                                               | Duration                                                                                  | CPU time |
| ----------- | ------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| **Bundled** |  10 million included per month <br /> +$0.50 per additional million | No charge for duration                                                                    | 50 milliseconds CPU time per invocation                    |
| **Unbound** |  1 million included per month <br /> +$0.15 per additional million  | 400,000 GB-s included per month <br /> +$12.50 per additional million GB-s<sup>2, 3</sup>  | 30 seconds of CPU time per invocation <br /> 15 minutes of CPU time per [Cron Trigger](/workers/configuration/cron-triggers/) or [Queue Consumer](/queues/reference/javascript-apis/#consumer) invocation        |

{{</table-wrap>}}

<sup>1</sup>  Inbound requests to your Worker. [Subrequests](/workers/platform/limits/#subrequests) to external services are not billed on a unit basis, but do impact the duration (wall-clock time) of your Worker.

<sup>2</sup>  Cloudflare will bill for duration charges based on the higher of your wall time or CPU time, with a multiple of 8 applied to the CPU time to account for the processing power allotted to your Worker. Cloudflare will not bill for wall time duration charges beyond the execution [limit](/workers/platform/limits/#worker-limits) given.

<sup>3</sup>  Duration billing will charge for the 128 MB of memory allocated to your Worker, regardless of actual usage. If your account has significant traffic to a single Worker, multiple instances of that Worker may run in the same isolate on the same physical machine and share the 128 MB of memory. These Workers are still billed as if they were separate instances, with each being charged as if it had its own 128 MB of memory.

#### Example pricing: Bundled Usage Model

A Worker that serves 100 million requests per month would have the following estimated costs:

{{<table-wrap>}}

|                    |  Monthly Costs      |  Formula                                                                      |
| ------------------ | ------------------- | ----------------------------------------------------------------------------- |
| **Workers Paid Plan**   |  $5                 |                                                                               |
| **Requests**       |  $45                | (100,000,000 requests - 10,000,000 included requests) / 1,000,000 * $0.50     |
| **Total**          |  $50                |                                                                                |

{{</table-wrap>}}

#### Example pricing: Unbound Usage Model

Consider a Worker that serves 100 million requests per month, with an average duration (wall-clock time) of 200 milliseconds per request. This translates to the following duration (wall-clock time) metrics:

- 0.2 seconds per request (200 milliseconds / 1000)
- 0.025 gigabyte seconds (GB-s) per request (0.2 seconds * 128 MB / 1024 MB)
- 2,500,000 gigabyte seconds (GB-s) per month (0.025 GB-s per request * 100,000,000 requests)

Resulting in the following estimated costs:

{{<table-wrap>}}

|                    |  Monthly Costs      |  Formula                                                                  |
| ------------------ | ------------------- | ------------------------------------------------------------------------- |
| **Workers Paid Plan**   |  $5.00              |                                                                           |
| **Requests**       |  $14.85             | (100,000,000 requests - 1,000,000 included requests) / 1,000,000 * $0.15  |
| **Duration**       |  $26.25             | (2,500,000 GB-s per month - 400,000 included GB-s) / 1,000,000 * $12.50   |
| **Total**          |  $46.10             |                                                                           |

{{</table-wrap>}}

### How to switch the usage model

Usage models can be changed at the individual Worker level: 
1. Log in to the [Cloudflare dashboard](https://dash.cloudflare.com) and select your account.
2. In Account Home, select **Workers & Pages**.
3. In **Overview**, select your Worker > **Settings** > **Usage Model**.

To change your default account-wide usage model:
1. Log in to the [Cloudflare dashboard](https://dash.cloudflare.com) and select your account.
2. In Account Home, select **Workers & Pages**.
3. Find **Usage Model** on the right-side menu > **Change**. 

Existing Workers will not be impacted when changing the default usage model. You may change the usage model for individual Workers without affecting your account-wide default usage model.


## Workers Trace Events Logpush

Workers Logpush is only available on the Workers Paid plan. 

{{<table-wrap>}}

|                             | Paid plan                          |
| --------------------------- | ---------------------------------- |
| Requests <sup>1</sup>       | 10 million / month, +$0.05/million |

{{</table-wrap>}}

<sup>1</sup> Workers Logpush charges for request logs that reach your end destination after applying filtering or sampling. 

## Workers KV

Workers KV is included in both the Free and Paid [Workers plans](/workers/platform/pricing/).

{{<table-wrap>}}

|                 | Free plan<sup>1</sup> | Paid plan                         |
| --------------- | --------------------- | --------------------------------- |
| Read requests   | 100,000 / day         | 10 million/month, + $0.50/million |
| Write requests  | 1,000 / day           | 1 million/month, + $5.00/million  |
| Delete requests | 1,000 / day           | 1 million/month, + $5.00/million  |
| List requests   | 1,000 / day           | 1 million/month, + $5.00/million  |
| Stored data     | 1 GB                  | 1 GB, + $0.50/ GB-month           |

{{</table-wrap>}}

<sup>1</sup> The Workers Free plan includes limited Workers KV usage. All limits reset daily at 00:00 UTC. If you exceed any one of these limits, further operations of that type will fail with an error.

{{<Aside type="note" header="KV documentation">}}

To learn more about KV, refer to the [KV documentation](/kv/).

{{</Aside>}}
## Queues

{{<Aside type="note">}}

Cloudflare Queues requires the [Workers Paid plan](/workers/platform/pricing/#workers) to use, but does not increase your monthly subscription cost.

{{</Aside>}}

Cloudflare Queues charges for the total number of operations against each of your queues during a given month.

* An operation is counted for each 64 KB of data that is written, read, or deleted.
* Messages larger than 64 KB are charged as if they were multiple messages: for example, a 65 KB message and a 127 KB message would both incur two operation charges when written, read, or deleted.
* A KB is defined as 1,000 bytes, and each message includes approximately 100 bytes of internal metadata.
* Operations are per message, not per batch. A batch of 10 messages (the default batch size), if processed, would incur 10x write, 10x read, and 10x delete operations: one for each message in the batch.
* There are no data transfer (egress) or throughput (bandwidth) charges.

{{<table-wrap>}}

|                     | Free Tier                    | Paid                       |
| ------------------- | ---------------------------- | -------------------------- |
| Standard operations | 1,000,000 operations / month | $0.40 / million operations |

{{</table-wrap>}}

In most cases, it takes 3 operations to deliver a message: 1 write, 1 read, and 1 delete. Therefore, you can use the following formula to estimate your monthly bill:

    ((Number of Messages * 3) - 1,000,000) / 1,000,000  * $0.40

Additionally:

* Each retry incurs a read operation. A batch of 10 messages that is retried would incur 10 operations for each retry.
* Messages that reach the maximum retries and that are written to a [Dead Letter Queue](/queues/reference/batching-retries/) incur a write operation for each 64 KB chunk. A message that was retried 3 times (the default), fails delivery on the fourth time and is written to a Dead Letter Queue would incur five (5) read operations.
* Messages that are written to a queue, but that reach the maximum persistence duration (or "expire") before they are read, incur only a write and delete operation per 64 KB chunk.

{{<Aside type="note" header="Queues billing examples">}}

To learn more about Queues pricing and review billing examples, refer to [Queues Pricing](/queues/platform/pricing/).

{{</Aside>}}

## D1

D1 is available on both the [Workers Free](#workers) and [Workers Paid](#workers) plans. 

|                                 | [Workers Free](/workers/platform/pricing/#workers) | [Workers Paid](/workers/platform/pricing/#workers)                 |
| ------------------------------- | -------------------------------------------------- | ------------------------------------------------------------------ |
| Rows read                       | 5 million / day                                    | First 25 billion / month included  + $0.001 / million rows |
| Rows written                    | 100,000 / day                                      | First 50 million / month included + $1.00 / million rows |
| Storage (per GB stored)         | 5 GB (total)                                        | First 5 GB included + $0.75 / GB-mo |



### Definitions
1. Rows read measure how many rows a query reads (scans), regardless of the size of each row. For example, if you have a table with 5000 rows and run a `SELECT * FROM table` as a full table scan, this would count as 5,000 rows read. A query that filters on an [unindexed column](/d1/build-databases/use-indexes/) may return fewer rows to your Worker, but is still required to read (scan) more rows to determine which subset to return.
2. Rows written measure how many rows were written to D1 database. A query that `INSERT` 10 rows into a `users` table would count as 10 rows written.
3. Row size or the number of columns in a row does not impact how rows are counted. A row that is 1 KB and a row that is 100 KB both count as one row.
4. Defining [indexes](/d1/build-databases/use-indexes/) on your table(s) reduces the number of rows read by a query when filtering on that indexed field. For example, if the `users` table has an index on a timestamp column `created_at`, the query `SELECT * FROM users WHERE created_at > ?1` would only need to read a subset of the table.
5. Indexes will add an additional written row when writes include the indexed column, as there are two rows written: one to the table itself, and one to the index. The performance benefit of an index and reduction in rows read will, in nearly all cases, offset this additional write.
6. Storage is based on gigabytes stored per month, and is based on the sum of all databases in your account. Tables and indexes both count towards storage consumed.
7. Free limits reset daily at 00:00 UTC. Monthly included limits reset based on your monthly subscription renewal date, which is determined by the day you first subscribed.
8. There are no data transfer (egress) or throughput (bandwidth) charges for data accessed from D1.

{{<Aside type="note" header="D1 billing">}}

Refer to [D1 Pricing](/d1/platform/pricing/) to learn more about how D1 is billed.

{{</Aside>}}

## Durable Objects

[Durable Objects](/durable-objects/) are only available on the [Workers Paid plan](/workers/platform/pricing/#workers).

{{<table-wrap>}}

|          | Paid plan                                         |
| -------- | ------------------------------------------------- |
| Requests<sup>1</sup> | 1 million, + $0.15/million                        |
| Duration<sup>2</sup> | 400,000 GB-s, + $12.50/million GB-s<sup>3,4</sup> |

{{</table-wrap>}}

<sup>1</sup> Requests include all incoming HTTP requests, WebSocket messages, and alarm invocations. There is no charge for outgoing WebSocket messages, nor for incoming [WebSocket protocol pings](https://www.rfc-editor.org/rfc/rfc6455#section-5.5.2).

<sup>2</sup> Application level auto-response messages handled by [`state.setWebSocketAutoResponse()`](/durable-objects/api/websockets/) will not incur additional wall-clock time, and so they will not be charged.

<sup>3</sup> Duration is billed in wall-clock time as long as the Object is active, but is shared across all requests active on an Object at once. Once your Object finishes responding to all requests, it will stop incurring duration charges. Calling `accept()` on a WebSocket in an Object will incur duration charges for the entire time the WebSocket is connected. If you prefer, use [`state.acceptWebSocket()`](/durable-objects/api/websockets/#state-methods-for-websockets) instead, which will stop incurring duration charges once all event handlers finish running.

<sup>4</sup> Duration billing charges for the 128 MB of memory your Durable Object is allocated, regardless of actual usage. If your account creates many instances of a single Durable Object class, Durable Objects may run in the same isolate on the same physical machine and share the 128 MB of memory. These Durable Objects are still billed as if they are allocated a full 128 MB of memory.

{{<Aside type="note" header="Durable Objects billing examples">}}

For more information and [examples of Durable Objects billing](/durable-objects/platform/pricing/#durable-objects-billing-examples), refer to [Durable Objects Pricing](/durable-objects/platform/pricing/).

{{</Aside>}}

## Durable Objects Transactional Storage API

The Durable Objects [Transactional Storage API](/durable-objects/api/transactional-storage-api) is only accessible from within Durable Objects. 

Durable Objects do not have to use the Transactional Storage API, but if your code does call methods on `state.storage`, it will incur the following additional charges:

{{<table-wrap>}}

|                                  | Paid plan                  |
| -------------------------------- | -------------------------- |
| Read request units<sup>1,2</sup> | 1 million, + $0.20/million |
| Write request units<sup>3</sup>  | 1 million, + $1.00/million |
| Delete requests<sup>4</sup>      | 1 million, + $1.00/million |
| Stored data<sup>5</sup>          | 1 GB, + $0.20/ GB-month    |

{{</table-wrap>}}

<sup>1</sup> A request unit is defined as 4 KB of data read or written. A request that writes or reads more than 4 KB will consume multiple units, for example, a 9 KB write will consume 3 write request units.

<sup>2</sup>  List operations are billed by read request units, based on the amount of data examined. For example, a list request that returns a combined 80 KB of keys and values will be billed 20 read request units. A list request that does not return anything is billed for 1 read request unit.

<sup>3</sup>  Each alarm write is billed as a single write request unit.

<sup>4</sup>  Delete requests are unmetered. For example, deleting a 100 KB value will be charged one delete request.

<sup>5</sup>  Durable Objects will be billed for stored data until the data is removed. Once the data is removed, the object will be cleaned up automatically by the system.

Requests that hit the [Durable Objects in-memory cache](/durable-objects/reference/in-memory-state/) or that use the [multi-key versions of `get()`/`put()`/`delete()` methods](/durable-objects/api/transactional-storage-api/) are billed the same as if they were a normal, individual request for each key.

## Vectorize

Vectorize is currently only available on the Workers paid plan.

|                                 | [Workers Paid](/workers/platform/pricing/#workers) | [Workers Free](/workers/platform/pricing/#workers) <sup>1</sup> |
| ------------------------------- | -------------------------------------------------- | -------------------------------------------------- |
| **Total queried vector dimensions** | First 50 million queried vector dimensions / month included + $0.040 per million | 30 million queried vector dimensions / month |
| **Total stored vector dimensions** | First 10 million stored vector dimensions + $0.040 per million | 5 million stored vector dimensions |

<sup>1</sup> Vectorize will be available to developers on the Workers Free plan in the future.
### Calculating vector dimensions

To calculate your potential usage, calculate the sum of your stored + queried vectors, multiply by the dimension size, and multiply by the unit price (divided by 1 million). The formula is defined as `(stored vectors + queried vectors) * dimensions * ($0.040 / 1000000)`

* For example, inserting 10,000 vectors of 768 dimensions each, and querying those 1,000 times per day (30,000 times per month) would be calculated as `(30000 * 768) = 23,040,000` queried dimensions and `(10000 * 768) = 7,680,000` stored dimensions (within the included monthly allocation)
* Separately, and excluding the included monthly allocation, this would be calculated as `(30,000+10,000) * 768 * ($0.040 / 1,000,000)` and sum to $1.23 per month. 

## Service bindings

Service bindings cost the same as any normal Worker. Each invocation is charged as if it is a request from the Internet.

If your Worker is on the Unbound usage model, you will be charged a single billable duration across all Workers triggered by a single incoming request.

For more information on how service bindings work, refer to [About Service bindings](/workers/configuration/bindings/about-service-bindings/).

## Fine Print

Workers Paid plan is separate from any other Cloudflare plan (Free, Professional, Business) you may have. If you are an Enterprise customer, reach out to your account team to confirm pricing details.

Only requests that hit a Worker will count against your limits and your bill. Since Cloudflare Workers runs before the Cloudflare cache, the caching of a request still incurs costs. Refer to [Limits](/workers/platform/limits/) to review definitions and behavior after a limit is hit.
