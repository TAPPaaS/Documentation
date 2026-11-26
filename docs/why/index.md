---
title: Why TAPPaaS
description: >
  Who is in control of your digital life? Why sovereignty is becoming the default,
  why it is architecture rather than a contract, and where TAPPaaS fits.
---

# Why TAPPaaS

Start with a simple question: **who is in control of your digital life?**

- **Your data**: where it lives, who can read it, and whose law applies to it.
- **Your costs**: who sets the price, and whether you can leave when it rises.
- **Your access**: whether you can still reach your own systems when a provider, a
  policy or the internet connection lets you down.

For most organisations, and most households, the honest answer is *someone else*.
Control was traded for convenience. TAPPaaS exists to give it back without giving up
the convenience.

## Sovereignty is becoming the default

In Europe this is no longer only a matter of taste. New rules ask organisations to
know where their data lives, to be able to leave a provider, and to prove that their
systems are kept secure:

| Rule | What it asks |
|---|---|
| **NIS2** (in the Netherlands: Cbw) | Manage cyber risk and report incidents, and be able to show it |
| **EU Data Act** | Switching and portability: lock-in becomes a liability |
| **Cyber Resilience Act** | Products secure by design over their whole lifecycle |
| **DORA** | Avoid piling critical workloads onto one foreign provider |

Every one of them asks for evidence. A platform that patches, records and reports
by itself makes that evidence cheap. Read more in [Digital Sovereignty](digital-sovereignty.md).

## Sovereignty is architecture, not a contract

![The cloud continuum: from public hyperscalers, across the glass wall, to private cloud on your own hardware](../assets/marketing/slide-1.png)

Every cloud sits somewhere on a continuum. On one side the public hyperscalers: fast,
convenient, and run on someone else's terms. They are adding "sovereign" offerings,
but as long as the infrastructure is owned and operated under another jurisdiction,
sovereignty is a promise in a contract. On the other side of the **glass wall** is
your own platform: your hardware, your premises, your law.

It is also about **resilience**: on your side of the wall, systems keep running when
the connection to the outside world does not.

## Why it is hard, and what TAPPaaS packages

The hyperscalers earned their place by **packaging**: hundreds of services made easy,
robust and automated. Running your own means providing the same four building blocks:

1. **Site**: the hardware, storage, network and firewall.
2. **Workloads**: the applications people use.
3. **People**: identity, single sign-on and access.
4. **Environments**: the boundaries, backups, patches and guardrails between them.

Doing that by hand means becoming your own cloud provider. TAPPaaS packages all four
from proven open-source components: **curated** (fewer, better choices),
**integrated** (identity, network, backup and ingress work as one), and
**automated** (installed, patched, backed up and monitored by the platform).

## Where TAPPaaS fits

| | Public cloud | EU sovereign cloud | Licensed private cloud | **TAPPaaS** | DIY open source |
|---|:-:|:-:|:-:|:-:|:-:|
| Your data stays under your control | ○ | ● | ● | **●** | ● |
| Runs on your own site, also offline | ◐ | ◐ | ● | **●** | ● |
| Ready-to-run applications | ○ | ○ | ○ | **●** | ○ |
| Patched, monitored and secured for you | ◐ | ◐ | ◐ | **●** | ○ |
| Your costs, yours to decide | ◐ | ◐ | ○ | **●** | ◐ |
| You can change it, or leave | ○ | ◐ | ○ | **●** | ● |

● yes · ◐ partly, or with effort · ○ no. A category view, not a verdict on any single
provider. The full comparison, domain by domain, is on
[tappaas.biz](https://tappaas.biz/comparison).

## Who it is for

- **Small and medium organisations**: their own office platform without a growing
  stack of subscriptions or a dedicated IT department.
- **Public bodies, NGOs and critical services**: systems that follow local law and
  keep working when connectivity does not.
- **Communities and households**: shared or family services, photos, documents and
  home automation under your own roof.

TAPPaaS is built by people who use it themselves, all of it free and open source.

## Go deeper

- [Digital Sovereignty](digital-sovereignty.md): what sovereignty means, in plain terms.
- [Examples](examples.md): what people run on TAPPaaS today.
- [Design Principles](../what/principles.md): the rules everything is built by.
- [Install](../install/index.md): choose hardware and bring up your platform.
